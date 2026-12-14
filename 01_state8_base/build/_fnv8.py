# -*- coding: utf-8 -*-
"""节点 5：用搬了缓冲的代理模块跑 blockfnv，拿三块 state 8 的整块 FNV。

为什么不能直接跑 s9.py blockfnv：codex_fread 的 PAGEBUF=0x11E5AA400（已解压的
loader）、STATE=0x11E5AAA00（wrapper 控制块）、WITNESS=0x11E5AA800（我们的回执
区）都在固件活区里，按原配置跑会把 loader 与控制块抹掉。本脚本把三个缓冲搬进
已实测全零的空地 0x11F502A80..0x11F502BB8（312 字节），装载址仍是 0x11F503000。

全程只写 RAM：蹦床、参数块、见证区、页缓冲都在我们的空地里；指针槽由
blockfnv.run_chunk 在 finally 里写回 0x11C758BE0 并回读校验。收尾把四个窗口
清回全零，让地址地图里的 verified-zero 继续成立。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kit.s9mod import blockfnv, core, dispatch, flashproxy
from kit.s9mod import session as session_mod
from kit.s9mod.arm.src import codex_fread

LOAD = 0x11F503000
PAGEBUF = 0x11F502A80
STATE = 0x11F502B80
WITNESS = 0x11F502BA8

EXPECT = {0: 0x96B33CE6, 1: 0x2ACB7521, 2: 0xAC4B8B05}

FORWARD = (
    'NAME', 'VERSION', 'FLASH_READ', 'MAGIC', 'SENTINEL', 'PAGE',
    'FNV_BASIS', 'FNV_PRIME', 'FRAME', 'MAX_BODY', 'PARAM_BLOCK_BYTES',
    'STAGE_ENTER', 'STAGE_DONE', 'STAGE_FAIL',
)


class Proxy(types.ModuleType):
    """把 codex_fread 的三个缓冲搬到空地，其余属性原样转发。"""

    def __init__(self) -> None:
        super().__init__('fread_proxy')
        for name in FORWARD:
            setattr(self, name, getattr(codex_fread, name))
        self.RAM_LOAD = LOAD
        self.PAGEBUF = PAGEBUF
        self.STATE = STATE
        self.WITNESS = WITNESS

    def build_source(self, extra: str = '') -> str:
        saved = (codex_fread.STATE, codex_fread.WITNESS, codex_fread.PAGEBUF)
        codex_fread.STATE = STATE
        codex_fread.WITNESS = WITNESS
        codex_fread.PAGEBUF = PAGEBUF
        try:
            return codex_fread.build_source(extra)
        finally:
            codex_fread.STATE, codex_fread.WITNESS, codex_fread.PAGEBUF = saved


def say(text: str) -> None:
    print(time.strftime('%H:%M:%S ') + text, flush=True)


def read_bytes(link, address: int, length: int) -> bytes:
    out = bytearray()
    while len(out) < length:
        blob = link.dq_bytes(address + len(out), 8)
        if len(blob) != 8:
            raise RuntimeError('读 0x%X 只拿到 %d 字节'
                               % (address + len(out), len(blob)))
        out.extend(blob)
    return bytes(out)


def nonzero_ranges(blob: bytes, base: int):
    ranges = []
    start = None
    for index, value in enumerate(blob):
        if value and start is None:
            start = index
        elif not value and start is not None:
            ranges.append((base + start, base + index))
            start = None
    if start is not None:
        ranges.append((base + start, base + len(blob)))
    return ranges


def windows(landing_bytes: int):
    return (
        ('pagebuf', PAGEBUF, 0x100),
        ('state', STATE, blockfnv.PARAM_BLOCK_BYTES),
        ('witness', WITNESS, blockfnv.WITNESS_BYTES),
        ('landing', LOAD, landing_bytes),
    )


def precheck(link, landing_bytes: int):
    report = {}
    dirty = False
    for name, address, length in windows(landing_bytes):
        blob = read_bytes(link, address, length)
        ranges = nonzero_ranges(blob, address)
        report[name] = {
            'address': '0x%X' % address,
            'bytes': length,
            'nonzero': [['0x%X' % lo, '0x%X' % hi] for lo, hi in ranges],
        }
        if ranges:
            dirty = True
            say('预检 %s 0x%X 有非零区间 %s'
                % (name, address, ['0x%X..0x%X' % item for item in ranges]))
    return report, dirty


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--blocks', default='0,1,2')
    parser.add_argument('--chunk', default='0x4000')
    parser.add_argument('--limit-chunks', type=int, default=0)
    parser.add_argument('--dry', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    blocks = tuple(int(item, 0) for item in args.blocks.split(',') if item.strip())
    chunk = int(args.chunk, 0)

    module = Proxy()
    plan = blockfnv.plan(module, load=LOAD)
    landing_bytes = plan.padded
    say('计划：%s' % plan.line())
    say('装载 0x%X %d 字节（补齐 %d），sha256 %s'
        % (plan.load, plan.length, plan.padded, plan.sha256))
    say('缓冲：pagebuf 0x%X / state 0x%X / witness 0x%X'
        % (PAGEBUF, STATE, WITNESS))
    say('期望（state 8）：%s'
        % ', '.join('块%d 0x%08X' % (index, EXPECT[index]) for index in blocks))

    stamp = time.strftime('%Y%m%d_%H%M%S')
    out_path = args.out or os.path.join(ROOT, 'build', 'fnv8_%s.json' % stamp)
    evidence = {
        'plan': plan.as_dict(),
        'blocks': list(blocks),
        'chunk': '0x%X' % chunk,
        'expect': {'%d' % index: '0x%08X' % EXPECT[index] for index in blocks},
        'buffers': {'pagebuf': '0x%X' % PAGEBUF, 'state': '0x%X' % STATE,
                    'witness': '0x%X' % WITNESS, 'load': '0x%X' % LOAD},
    }

    sess = session_mod.open_session(source='serial', port=args.port,
                                    record=True, log_title='fnv8')
    link = None
    ok = True
    try:
        model, firmware = sess.identify()
        say('identify %s / %s' % (model, firmware))
        sess.assert_firmware()
        evidence['identify'] = '%s / %s' % (model, firmware)
        link = sess.link
        if not (hasattr(link, 'native') and hasattr(link, 'read_ow')):
            link = flashproxy.FlashProxy(link)
        runner = dispatch.Dispatch(link)
        pointer_before = runner.read_pointer()
        evidence['pointer_before'] = '0x%X' % pointer_before
        say('指针槽原值 0x%X' % pointer_before)

        pre, dirty = precheck(link, landing_bytes)
        evidence['precheck'] = pre
        if dirty:
            say('预检失败：目标窗口不是全零，一个字节都不写')
            ok = False
            return 3
        say('预检通过：四个窗口全零')

        if args.dry:
            say('dry-run 结束（未写任何内存）')
            evidence['result'] = 'dry-run'
            return 0

        chunks_done = 0
        stopped = False
        block_results = []
        for block in blocks:
            base = int(core.PERSISTENT_BLOCKS[block])
            size = int(core.PERSISTENT_BLOCK_SIZE)
            state = int(module.FNV_BASIS)
            offset = 0
            rows = []
            while offset < size:
                if args.limit_chunks and chunks_done >= args.limit_chunks:
                    say('达到 --limit-chunks %d，提前收尾' % args.limit_chunks)
                    stopped = True
                    break
                length = min(chunk, size - offset)
                link.eq_bytes(WITNESS, b'\x00' * blockfnv.WITNESS_BYTES)
                result = blockfnv.run_chunk(
                    link, plan, base + offset, length, fnv=state, dest=0,
                    module=module, log=lambda line: say('  ' + line))
                state = result.fnv
                offset += length
                chunks_done += 1
                rows.append({
                    'src': '0x%X' % result.src,
                    'length': result.length,
                    'fnv_in': '0x%08X' % result.fnv_in,
                    'fnv': '0x%08X' % result.fnv,
                    'done': result.done,
                    'verdict': result.verdict,
                    'native': (None if result.native_value is None
                               else '0x%08X' % result.native_value),
                    'witness': ['0x%08X' % word
                                for word in result.witness.get('words', [])],
                    'pointer_after': '0x%X' % result.pointer_after,
                    'restored': result.restored,
                    'written_qwords': result.written_qwords,
                })
                say('块 %d 段 %d：src 0x%X len 0x%X -> fnv 0x%08X %s'
                    % (block, len(rows), result.src, result.length,
                       result.fnv, result.verdict))
                if result.verdict != blockfnv.VERDICT_OK:
                    ok = False
                    stopped = True
                    break
            complete = offset >= size
            expect = EXPECT[block]
            match = complete and (state & 0xFFFFFFFF) == (expect & 0xFFFFFFFF)
            say('块 %d：%s 整块 fnv 0x%08X，期望 0x%08X，%s'
                % (block, '读全' if complete else '未读全', state, expect,
                   '命中' if match else '不符'))
            block_results.append({
                'block': block,
                'base': '0x%X' % base,
                'complete': complete,
                'fnv': '0x%08X' % (state & 0xFFFFFFFF),
                'expect': '0x%08X' % expect,
                'match': match,
                'chunks': rows,
            })
            if not match:
                ok = False
            if stopped:
                break
        evidence['block_results'] = block_results
        evidence['chunks_done'] = chunks_done
    except Exception as exc:  # noqa: BLE001 -- 失败也要留下指针槽读数
        ok = False
        evidence['error'] = '%s: %s' % (type(exc).__name__, exc)
        say('异常：%s: %s' % (type(exc).__name__, exc))
        if link is not None:
            try:
                after = dispatch.Dispatch(link).read_pointer()
                evidence['pointer_after_error'] = '0x%X' % after
                say('异常后指针槽 0x%X' % after)
            except Exception as inner:  # noqa: BLE001
                say('异常后读指针槽失败：%s' % inner)
    finally:
        if link is not None and not args.dry:
            try:
                for _name, address, length in windows(landing_bytes):
                    link.eq_bytes(address, b'\x00' * length)
                post, dirty_after = precheck(link, landing_bytes)
                evidence['postcheck'] = post
                after = dispatch.Dispatch(link).read_pointer()
                evidence['pointer_after'] = '0x%X' % after
                say('收尾：指针槽 0x%X，窗口全零=%s'
                    % (after, not dirty_after))
                if dirty_after:
                    ok = False
            except Exception as exc:  # noqa: BLE001
                ok = False
                evidence['cleanup_error'] = '%s: %s' % (type(exc).__name__, exc)
                say('收尾失败：%s: %s' % (type(exc).__name__, exc))
        try:
            recording = sess.take_recording()
            if recording is not None:
                rec_path = out_path.replace('.json', '_recording.json')
                with open(rec_path, 'w', encoding='utf-8') as handle:
                    json.dump(recording, handle, ensure_ascii=False, indent=2)
                say('录制已落盘 %s' % rec_path)
        except Exception as exc:  # noqa: BLE001
            say('录制落盘失败：%s' % exc)
        evidence['result'] = 'ok' if ok else 'failed'
        with open(out_path, 'w', encoding='utf-8') as handle:
            json.dump(evidence, handle, ensure_ascii=False, indent=2)
        say('证据已落盘 %s' % out_path)
        sess.close()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
