// Lossless Panasonic RawFormat 8 delta coding with identity linearization.
// Format interpretation informed by LibRaw's pana8.cpp and tiff.cpp.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <future>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

using Path = std::filesystem::path;
using Pixels = std::vector<uint16_t>;

static void require(bool valid, const char* message) {
    if (!valid) throw std::runtime_error(message);
}

constexpr auto reverse_bytes() {
    std::array<unsigned, 256> table{};
    for (unsigned i = 1; i < 256; ++i)
        table[i] = (table[i >> 1] >> 1) | ((i & 1) << 7);
    return table;
}
constexpr auto rev8 = reverse_bytes();
constexpr unsigned reverse_bits(unsigned value, unsigned n) {
    return ((rev8[value & 255] << 8) | rev8[value >> 8]) >> (16 - n);
}
constexpr auto bit_lengths() {
    std::array<unsigned, 256> table{};
    for (unsigned i = 1; i < 256; ++i) table[i] = 1 + table[i >> 1];
    return table;
}
constexpr auto lengths = bit_lengths();

struct Bits {
    // A token has at most 16 Huffman bits and 16 value bits. Allocate once,
    // without touching unused pages. The tail holds the final padded word and decoder lookahead.
    explicit Bits(size_t samples) : bytes(new uint8_t[samples * 4 + 16]) {}
    std::unique_ptr<uint8_t[]> bytes;
    size_t used = 0;
    uint64_t acc = 0, count = 0;
    unsigned fill = 0;
    // n <= 56, with at most seven bits carried in from the previous token.
    // Write a lookahead word; only its complete bytes advance the cursor.
    void put_rev(uint64_t value, unsigned n) {
        acc |= value << fill;
        fill += n;
        count += n;
        for (unsigned i = 0; i < 8; ++i) bytes[used+i] = uint8_t(acc >> (8*i));
        unsigned complete = fill / 8;
        used += complete;
        acc >>= 8 * complete;
        fill %= 8;
    }
    void finish() {
        for (unsigned i = 0; i < fill; i += 8) bytes[used++] = uint8_t(acc >> i);
        size_t end = (used + 7) / 8 * 8 + 8;
        std::fill(bytes.get()+used, bytes.get()+end, 0);
        used = end;
    }
};

struct Code { unsigned n, reversed; };
using Table = std::vector<Code>;
Table read_table(const Path& path) {
    std::ifstream input(path);
    std::array<Code,17> huff{};
    for (auto& code : huff) {
        unsigned v;
        require(bool(input >> code.n >> v) && code.n >= 1 && code.n <= 16 &&
                v < (1u << code.n), "invalid Huffman table");
        code.reversed = reverse_bits(v, code.n);
    }
    require((input >> std::ws).eof(), "trailing Huffman entries");
    // One lookup gives the whole pre-reversed token, shared across stripes.
    Table table(2*65535+1);
    for (int delta = -65535; delta <= 65535; ++delta) {
        unsigned mag = unsigned(std::abs(delta));
        unsigned n = mag < 256 ? lengths[mag] : 8 + lengths[mag >> 8];
        auto code = huff[n];
        if (n) {
            unsigned value = delta < 0 ? unsigned(delta + int((1u << n)-1)) : mag;
            code.reversed |= reverse_bits(value, n) << code.n;
        }
        table[65535+delta] = {code.n+n, code.reversed};
    }
    return table;
}

std::unique_ptr<uint16_t[]> read_pixels(const Path& path, int w, int h) {
    auto count = size_t(w) * h;
    require(std::filesystem::file_size(path) == count * sizeof(uint16_t), "mosaic size mismatch");
    std::unique_ptr<uint16_t[]> pixels(new uint16_t[count]);
    std::ifstream input(path, std::ios::binary);
    require(bool(input.read(reinterpret_cast<char*>(pixels.get()), count * 2)), "mosaic read failed");
    return pixels;
}
void write_bytes(const Path& path, const void* data, size_t size) {
    // libc++ filebuf otherwise splits a full stripe into thousands of writes.
    std::vector<char> buffer(std::min(size, size_t(1024*1024)));
    std::ofstream file;
    file.rdbuf()->pubsetbuf(buffer.data(), buffer.size());
    file.open(path, std::ios::binary);
    file.write(static_cast<const char*>(data), size);
    file.close();
    require(bool(file), "output write failed");
}

struct Stripe { int left, width; Path bin, bits; };
uint64_t encode(const uint16_t* mosaic, int w, int h, const Stripe& stripe, const Table& table) {
    Bits out(size_t(stripe.width)*h);
    std::array<int, 4> row_start{};
    for (int y = 0; y < h; y += 2) {
        auto pred = row_start;
        for (int x = stripe.left; x < stripe.left + stripe.width; x += 2) {
            const auto* p = mosaic + size_t(y)*w + x;
            std::array<int, 4> values{p[0], p[w], p[1], p[w+1]};
            std::array<Code,4> codes;
            unsigned n = 0;
            for (int c = 0; c < 4; ++c) {
                codes[c] = table[65535 + values[c] - pred[c]];
                n += codes[c].n;
            }
            if (n <= 56) {
                uint64_t first = codes[0].reversed | (uint64_t(codes[1].reversed) << codes[0].n);
                uint64_t last = codes[2].reversed | (uint64_t(codes[3].reversed) << codes[2].n);
                out.put_rev(first | (last << (codes[0].n+codes[1].n)), n);
            } else {
                for (auto code : codes) out.put_rev(code.reversed, code.n);
            }
            pred = values;
            if (x == stripe.left) row_start = values;
        }
    }
    out.finish();
    write_bytes(stripe.bin, out.bytes.get(), out.used);
    auto count = std::to_string(out.count) + "\n";
    write_bytes(stripe.bits, count.data(), count.size());
    return out.count;
}

struct Params {
    int sw, sh, dw, dh, x, y, w, h, left, top, x0, y0, x1, y1;
    int src_bayer_xor = 0, dst_bayer_xor = 0;
    float src_white, dst_max = 16383.f;
    float black[4], scale, ceiling, target, pedestal, m[3][3];
    std::vector<Stripe> stripes;
};

template<class... T> void parse_line(const std::string& line, T&... values) {
    std::istringstream row(line);
    require(bool((row >> ... >> values)) && (row >> std::ws).eof(), "invalid parameter line");
}
template<class... T> void read_line(std::ifstream& input, T&... values) {
    std::string line;
    require(bool(std::getline(input, line)), "missing parameter line");
    parse_line(line, values...);
}

constexpr int max_dim = 32768;
constexpr uint64_t max_pixels = 268435456ULL;

std::vector<Stripe> read_stripes(std::ifstream& input, int count, int width,
                                 const std::vector<Path>& args, size_t first) {
    require(count >= 1 && count <= width/2 && args.size() == first + 2*size_t(count),
            "stripe count mismatch");
    std::vector<Stripe> stripes;
    int next = 0;
    for (int i = 0; i < count; ++i) {
        Stripe s{0,0,args[first+2*i],args[first+2*i+1]};
        read_line(input, s.left, s.width);
        require(s.left == next && s.width > 0 && s.width % 2 == 0 &&
                s.width <= width - next, "invalid stripe geometry");
        next += s.width;
        stripes.push_back(s);
    }
    require(next == width && (input >> std::ws).eof(), "invalid stripe coverage or trailing parameters");
    return stripes;
}

Params read_params(const std::vector<Path>& args) {
    std::ifstream input(args[3]);
    Params p{};
    std::string first;
    require(bool(std::getline(input, first)), "missing parameter line");
    bool v2 = first.rfind("V2 ", 0) == 0;
    if (v2) {
        parse_line(first.substr(3), p.src_bayer_xor, p.dst_bayer_xor, p.src_white, p.dst_max);
        require(p.src_bayer_xor >= 0 && p.src_bayer_xor <= 3 &&
                p.dst_bayer_xor >= 0 && p.dst_bayer_xor <= 3 && p.src_white > 0 &&
                p.src_white <= 65535 && p.dst_max > 0 && p.dst_max <= 65535, "invalid V2 header");
        read_line(input, p.sw, p.sh, p.dw, p.dh);
    } else {
        parse_line(first, p.sw, p.sh, p.dw, p.dh);
    }
    read_line(input, p.x, p.y, p.w, p.h, p.left, p.top);
    read_line(input, p.x0, p.y0, p.x1, p.y1);
    read_line(input, p.black[0], p.black[1], p.black[2], p.black[3]);
    read_line(input, p.scale, p.ceiling, p.target, p.pedestal);
    read_line(input, p.m[0][0], p.m[0][1], p.m[0][2], p.m[1][0], p.m[1][1],
              p.m[1][2], p.m[2][0], p.m[2][1], p.m[2][2]);
    auto axis = [](int src, int dst, int origin, int n, int inset, int lo, int hi) {
        return src >= 4 && src <= max_dim && dst >= 4 && dst <= max_dim && n >= 4 &&
            n <= dst && n <= src && lo >= 0 && lo <= origin && hi >= 1 && hi < src &&
            origin <= hi - n + 1 && inset >= 0 && inset <= dst - n &&
            ((src | dst | origin | n | inset | lo) & 1) == 0 && (hi & 1);
    };
    require(axis(p.sw,p.dw,p.x,p.w,p.left,p.x0,p.x1) &&
            axis(p.sh,p.dh,p.y,p.h,p.top,p.y0,p.y1) &&
            uint64_t(p.sw)*p.sh <= max_pixels && uint64_t(p.dw)*p.dh <= max_pixels, "invalid crop or optical bounds");
    if (!v2) p.src_white = p.scale == 1 ? 16383.f : 4095.f;
    bool valid_scale = v2 ? std::isfinite(p.scale) && p.scale > 0 : p.scale == 1 || p.scale == 4;
    require(valid_scale && p.ceiling > 0 && p.ceiling <= p.dst_max &&
            p.target > 0 && p.pedestal >= 0 && p.target + p.pedestal <= p.dst_max, "invalid signal range");
    for (float b : p.black) require(b >= 0 && b < p.src_white, "invalid black level");
    for (auto& row : p.m) for (float v : row) require(std::isfinite(v), "invalid matrix");
    int count;
    read_line(input, count);
    if (args[1] == "--map") {
        require(count == 0 && (input >> std::ws).eof(), "map mode expects zero stripes");
        return p;
    }
    p.stripes = read_stripes(input, count, p.dw, args, 6);
    return p;
}

int clamp_parity(int v, int lo, int hi) {
    return v < lo ? lo + (v & 1) : v > hi ? hi - 1 + (v & 1) : v;
}

struct Counts { uint64_t neg = 0, high = 0; };
template<bool interior>
float transform(const uint16_t* src, const Params& p, int sy, int sx, int col) {
    // Match the individual float32 operations in the Studio reference.
#pragma STDC FP_CONTRACT OFF
    auto sample = [&](int dy, int dx) {
        int y = sy + dy, x = sx + dx;
        if constexpr (!interior) {
            y = clamp_parity(y, p.y0, p.y1);
            x = clamp_parity(x, p.x0, p.x1);
        }
        return (src[size_t(y)*p.sw+x] - p.black[2*(y & 1)+(x & 1)]) * p.scale;
    };
    float self = sample(0,0);
    float v2 = sample(-2,0) + sample(2,0), h2 = sample(0,-2) + sample(0,2);
    float v1 = sample(-1,0) + sample(1,0), h1 = sample(0,-1) + sample(0,1);
    float diag = sample(-1,-1) + sample(-1,1) + sample(1,-1) + sample(1,1);
    auto missing = [&](float sum) { return std::clamp(sum * .125f, 0.f, p.ceiling); };
    float r, g, b;
    int src_phase = (2*(sy & 1) + (sx & 1)) ^ p.src_bayer_xor;
    if (src_phase == 0 || src_phase == 3) {
        g = missing(4*self - (v2+h2) + 2*(v1+h1));
        float opposite = missing(6*self - 1.5f*(v2+h2) + 2*diag);
        r = src_phase == 0 ? self : opposite;
        b = src_phase == 3 ? self : opposite;
    } else {
        g = self;
        float horiz = missing(5*self + .5f*v2 - (h2+diag) + 4*h1);
        float vert  = missing(5*self + .5f*h2 - (v2+diag) + 4*v1);
        r = src_phase == 1 ? horiz : vert;
        b = src_phase == 1 ? vert : horiz;
    }
    float result = r*p.m[0][col] + g*p.m[1][col] + b*p.m[2][col];
    float u = std::max({0.f,r,g,b}) / p.ceiling;
    auto smooth = [](float t) { t = std::min(t, 1.f); return t*t*(3-2*t); };
    if (u > .94f) {
        result *= 1 + smooth((u-.94f)/.06f)*(p.target/p.ceiling-1);
        float own = (col == 0 ? r : col == 1 ? g : b) / p.ceiling;
        if (own > .985f && result < p.target)
            result += smooth((own-.985f)/.015f)*(p.target-result);
    }
    return result;
}

Counts map_rows(const uint16_t* src, Pixels& dest, const Params& p, int first, int end) {
    Counts counts;
    for (int y = first; y < end; ++y) {
        int sy = p.y + y - p.top;
        bool active_y = y >= p.top && y < p.top+p.h;
        for (int x = 0; x < p.dw; ++x) {
            int sx = p.x + x - p.left;
            int dst_phase = ((y & 1)*2 + (x & 1)) ^ p.dst_bayer_xor;
            int col = dst_phase == 0 ? 0 : dst_phase == 3 ? 2 : 1;
            bool inside = sy >= p.y0+2 && sy <= p.y1-2 && sx >= p.x0+2 && sx <= p.x1-2;
            float result = inside ? transform<true>(src,p,sy,sx,col) : transform<false>(src,p,sy,sx,col);
            if (active_y && x >= p.left && x < p.left+p.w) {
                counts.neg += result < 0;
                counts.high += result > p.target;
            }
            dest[size_t(y)*p.dw+x] = uint16_t(std::lrintf(std::clamp(result+p.pedestal, 0.f, p.dst_max)));
        }
    }
    return counts;
}

void encode_stripes(const uint16_t* mosaic, int w, int h, const std::vector<Stripe>& stripes,
                    const Table& table) {
    // Bound concurrent workers even for templates with thousands of narrow stripes.
    size_t n = std::min<size_t>(std::clamp(std::thread::hardware_concurrency(), 1u, 8u), stripes.size());
    std::vector<std::future<void>> workers;
    for (size_t i = 0; i < n; ++i) {
        workers.push_back(std::async(std::launch::async, [&, i] {
            for (size_t j = i; j < stripes.size(); j += n)
                encode(mosaic, w, h, stripes[j], table);
        }));
    }
    for (auto& worker : workers) worker.get();
}

void run_encode(const std::vector<Path>& args) {
    require(args.size() >= 7, "invalid encode arguments");
    std::ifstream input(args[3]);
    int w, h, count;
    read_line(input, w, h);
    require(w >= 2 && h >= 2 && w <= max_dim && h <= max_dim &&
            ((w | h) & 1) == 0 && uint64_t(w)*h <= max_pixels, "invalid mosaic dimensions");
    read_line(input, count);
    auto stripes = read_stripes(input, count, w, args, 5);
    auto pixels = read_pixels(args[2], w, h);
    encode_stripes(pixels.get(), w, h, stripes, read_table(args[4]));
    std::cout << "encoded_samples=" << uint64_t(w)*h << " stripes=" << count << '\n';
}

void run_mapping(const std::vector<Path>& args) {
    bool map_only = args[1] == "--map";
    require(map_only ? args.size() == 5 : args.size() >= 8, "invalid mapping arguments");
    auto p = read_params(args);
    auto table = map_only ? Table{} : read_table(args[4]);
    auto src = read_pixels(args[2], p.sw, p.sh);
    Pixels mosaic(size_t(p.dw)*p.dh);
    int n = std::min(int(std::clamp(std::thread::hardware_concurrency(), 1u, 8u)), p.dh/2);
    std::vector<std::future<Counts>> workers;
    for (int i = 0; i < n; ++i)
        workers.push_back(std::async(std::launch::async, map_rows, src.get(), std::ref(mosaic),
            std::cref(p), (p.dh/2*i/n)*2, (p.dh/2*(i+1)/n)*2));
    Counts total;
    for (auto& worker : workers) {
        auto c = worker.get();
        total.neg += c.neg;
        total.high += c.high;
    }
    if (map_only) {
        write_bytes(args[4], mosaic.data(), mosaic.size()*2);
        return;
    }
    auto written = std::async(std::launch::async, write_bytes, args[5], mosaic.data(), mosaic.size()*2);
    encode_stripes(mosaic.data(), p.dw, p.dh, p.stripes, table);
    written.get();
    std::cout << "neg_count=" << total.neg << " high_count=" << total.high
              << " active_samples=" << uint64_t(p.w)*p.h << '\n';
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    try {
        std::vector<Path> args(argv, argv+argc);
        if (argc > 1 && (args[1] == "--convert" || args[1] == "--map")) run_mapping(args);
        else if (argc > 1 && args[1] == "--encode") run_encode(args);
        else {
            require(argc == 9, "expected mosaic width height left stripe_width table output bits");
            int w = std::stoi(argv[2]), h = std::stoi(argv[3]);
            Stripe s{std::stoi(argv[4]), std::stoi(argv[5]), args[7], args[8]};
            require(w > 0 && h > 0 && h%2 == 0 && s.width > 0 && s.width%2 == 0 &&
                    s.left >= 0 && s.left <= w-s.width, "invalid geometry");
            auto pixels = read_pixels(args[1], w, h);
            auto count = encode(pixels.get(), w, h, s, read_table(args[6]));
            std::cout << "encoded_samples=" << uint64_t(s.width)*h << " bits="
                      << count << " bytes=" << std::filesystem::file_size(args[7]) << '\n';
        }
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
