# -*- coding: utf-8 -*-
"""按导入闭包算出「核心依赖」文件集合，输出保留/移出清单。

只做静态分析：解析每个 .py 的 import / from-import / importlib 字面量，
再从真实入口（工具脚本、build 脚本、prores 包、裁剪后的 s9.py 所需模块）
出发求闭包。动态导入按字面量字符串识别。
"""
from __future__ import annotations

import ast
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(ROOT, "01_state8_base")
PACK = os.path.join(ROOT, "02_sd_autostart_packs")

# 入口脚本：这些文件本身保留，它们的导入必须全部可达。
ENTRY_FILES = [
    os.path.join(BASE, "s9.py"),
    os.path.join(BASE, "tools", "s9_tool.py"),
    os.path.join(BASE, "tools", "selftest_base.py"),
    os.path.join(BASE, "tools", "exit_service.py"),
    os.path.join(BASE, "build", "_install.py"),
    os.path.join(BASE, "build", "_fnv8.py"),
    os.path.join(BASE, "build", "_flashprobe.py"),
    os.path.join(BASE, "archive", "state8", "tools", "verify_archive.py"),
    os.path.join(BASE, "archive", "state8", "tools", "plan.py"),
]

# 裁剪后的 s9.py 只会导入这四个模块（hookcheck 子命令所需）。
SLIM_S9_MODULES = ["kit.s9mod.hookcheck", "kit.s9mod.report",
                   "kit.s9mod.recorder", "kit.s9mod.session"]

# 模块名 -> 文件路径
MODMAP = {}
for dirpath, dirnames, filenames in os.walk(BASE):
    dirnames[:] = [d for d in dirnames if d != "__pycache__"]
    for name in filenames:
        if not name.endswith(".py"):
            continue
        full = os.path.join(dirpath, name)
        rel = os.path.relpath(full, BASE).replace(os.sep, ".")
        mod = rel[:-3]
        if mod.endswith(".__init__"):
            mod = mod[: -len(".__init__")]
        MODMAP[mod] = full

# prores 包的 .py 也建映射（它们导入 kit.*）
PACKMAP = {}
for dirpath, dirnames, filenames in os.walk(PACK):
    dirnames[:] = [d for d in dirnames if d != "__pycache__"]
    for name in filenames:
        if name.endswith(".py"):
            PACKMAP[os.path.join(dirpath, name)] = None


def package_of(path: str) -> str:
    """文件所在包名：普通模块取所在目录，__init__.py 取自身。"""
    rel = os.path.relpath(path, BASE).replace(os.sep, ".")
    if rel.endswith(".__init__.py"):
        return rel[: -len(".__init__.py")]
    return rel[: -len(".py")].rsplit(".", 1)[0]


def imports_of(path: str) -> set:
    """一个文件里出现的所有可解析模块名（含相对导入与动态导入字面量）。"""
    with open(path, "r", encoding="utf-8") as handle:
        src = handle.read()
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        print("语法错误 %s: %s" % (path, exc), file=sys.stderr)
        return set()
    pkg = package_of(path)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = pkg.split(".")
                base_parts = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
                base = ".".join(base_parts)
                if node.module:
                    found.add(base + "." + node.module)
                    for alias in node.names:
                        found.add(base + "." + node.module + "." + alias.name)
                else:
                    for alias in node.names:
                        found.add(base + "." + alias.name)
            elif node.module:
                found.add(node.module)
                for alias in node.names:
                    found.add(node.module + "." + alias.name)
        elif isinstance(node, ast.Call):
            func = node.func
            name = None
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            if name in ("import_module", "__import__") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.add(arg.value)
    # 任何看起来像模块路径的字符串常量都算引用（注册表、packages 列表、
    # 文档字符串里的模块名都可能是运行时解析目标）
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.strip()
            if text.startswith("kit.s9mod") and " " not in text:
                found.add(text)
            elif text.startswith("codex_") and text.isidentifier():
                found.add("kit.s9mod.arm.src." + text)
                found.add("kit.s9mod.arm.persist." + text)
    # MODULES 表里的模块名（arm/__init__.py 用字符串登记源码模块）
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    if value.value.startswith("kit.s9mod"):
                        found.add(value.value)
    return found


def resolve(name: str):
    """把模块名解析成文件；返回 None 表示不是本项目模块。"""
    if name in MODMAP:
        return MODMAP[name]
    # from kit.s9mod import x 也会产生 kit.s9mod.x；逐级回退
    parts = name.split(".")
    while parts:
        cand = ".".join(parts)
        if cand in MODMAP:
            return MODMAP[cand]
        parts.pop()
    return None


def ancestors(path: str) -> list:
    """一个模块文件的全部父包 __init__.py（导入子模块时必然被加载）。"""
    out = []
    rel = os.path.relpath(path, BASE).replace(os.sep, ".")
    parts = rel.split(".")
    for i in range(1, len(parts)):
        cand = ".".join(parts[:i])
        init = MODMAP.get(cand + ".__init__")
        if init is None:
            cand_file = os.path.join(BASE, *parts[:i], "__init__.py")
            if os.path.exists(cand_file):
                init = cand_file
        if init:
            out.append(init)
    return out


seen = set()
queue = []

for path in ENTRY_FILES:
    if os.path.exists(path):
        seen.add(path)
        queue.append(path)

# 裁剪后的 s9.py 依赖
for mod in SLIM_S9_MODULES:
    target = resolve(mod)
    if target and target not in seen:
        seen.add(target)
        queue.append(target)

# prores 包的全部 .py 也算入口
for path in PACKMAP:
    if path not in seen:
        seen.add(path)
        queue.append(path)

while queue:
    current = queue.pop()
    for name in imports_of(current):
        target = resolve(name)
        if target and target not in seen:
            seen.add(target)
            queue.append(target)
    for parent in ancestors(current):
        if parent not in seen:
            seen.add(parent)
            queue.append(parent)

kept = sorted(p for p in seen if p.startswith(BASE))
allpy = sorted(MODMAP.values())
moved = [p for p in allpy if p not in seen]

print("== 保留 .py：%d 个 ==" % len(kept))
for path in kept:
    print("  KEEP  %s" % os.path.relpath(path, ROOT).replace(os.sep, "/"))
print()
print("== 可移出 .py：%d 个 ==" % len(moved))
for path in moved:
    print("  MOVE  %s" % os.path.relpath(path, ROOT).replace(os.sep, "/"))
