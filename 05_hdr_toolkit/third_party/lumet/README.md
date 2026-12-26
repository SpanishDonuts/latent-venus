# Lumet Pana8 encoder (vendored)

`encode_pana8.cpp` is copied unchanged from [Lumet](https://github.com/JAY201368/Lumet)
(`converter/encode_pana8.cpp`, commit b108b06), MIT licence, see `LICENSE`.
It encodes Panasonic RawFormat 8 stripes. `venus_hdr.rw2` drives its `--encode` mode.

Build once:

```bash
c++ -std=c++17 -O3 -pthread encode_pana8.cpp -o encode_pana8
```

On Luis's S9 file P1000294.RW2 (12-bit), decoding the raw data and re-encoding it
with this encoder, the camera's Huffman table and stripe layout, plus 4 zero rows
per stripe, reproduces the camera's raw data byte for byte.
