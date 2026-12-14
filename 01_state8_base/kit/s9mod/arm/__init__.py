# -*- coding: utf-8 -*-
"""机内模块的汇编源码与构建入口。

这里的每个模块都是本项目的原创源码：没有外部 blob、没有第三方许可文本。
src 放源码，persist 放持久化 helper 的源码；build 把源码编成能上卡的字节。
"""

from __future__ import annotations

from typing import Any, Dict, List

from .. import card

__all__ = ["MODULES", "PERSIST_MAX_BYTES", "module_names", "build_module",
           "build_all", "autorun_module", "persist_module"]

PERSIST_MAX_BYTES = 0x7E0
"""加载器接受的模块体上限（docs/43 内层 0x11E5AA494 的 len 检查）。"""

MODULES = (
    ("S9AUTO", "autorun", "codex_boot"),
    ("S9PERS", "persist", "codex_persist"),
    ("S9TRMP", "test", "codex_tramp"),
    ("S9MOVE", "test", "codex_mover"),
    # 机上补丁引擎：kind 必须是 autorun（magic 0x31433953 + tag 0x210），否则过不了
    # 卡读四校验（docs/65）。它不进 artifacts.build_image() 的固定三件套。
    ("S9PTCH", "autorun", "codex_patch"),
)


def _load(module_name: str) -> Any:
    """按源码模块名导入。

    Args:
        module_name: 模块名（不带包前缀）。

    Returns:
        模块对象。

    Raises:
        ImportError: 源码不存在。
    """
    from importlib import import_module
    for package in ("%s.src" % __name__, "%s.persist" % __name__):
        try:
            return import_module("%s.%s" % (package, module_name))
        except ModuleNotFoundError as exc:
            if exc.name not in ("%s.%s" % (package, module_name), package):
                raise
    raise ImportError("%s 在两个源码包里都找不到" % module_name)


def module_names() -> List[str]:
    """可编模块名。

    Returns:
        模块名列表。
    """
    return [item[0] for item in MODULES]


def _kind_of(source_module: str) -> str:
    """源码模块名到卡类别。

    Args:
        source_module: 模块名。

    Returns:
        类别字符串。
    """
    for name, kind, mod in MODULES:
        if mod == source_module:
            return kind
    return "test"


def build_module(source_module: str, extra: str = "") -> Any:
    """把一个源码模块编成卡模块。

    Args:
        source_module: 源码模块名，如 codex_boot。
        extra: 追加到源码末尾的额外汇编。

    Returns:
        CardModule。
    """
    module = _load(source_module)
    source = module.build_source(extra) if extra else module.build_source()
    kind = _kind_of(source_module)
    if source_module == "codex_persist":
        # 持久化模块是「测试」类别（magic S9C1 之外的 S9M1 只给菜单），但加载器
        # 对它的长度上限是 0x7E0，这里在打包前就把越界挡住，免得把不可能装的
        # 模块写进卡里才发现。
        body = card.assemble(source)
        if len(body) > PERSIST_MAX_BYTES:
            raise card.CardError(
                "持久化模块体 %d 字节，超过加载器上限 0x%X"
                % (len(body), PERSIST_MAX_BYTES))
        return card.build_module(source, kind=kind,
                                 reserved=card.HEADER_RESERVED)
    return card.build_module(source, kind=kind,
                             reserved=card.HEADER_RESERVED)


def build_all() -> Dict[str, Any]:
    """编出全部模块。

    Returns:
        名字到 CardModule 的映射。
    """
    return dict((name, build_module(mod)) for name, _kind, mod in MODULES)


def autorun_module() -> Any:
    """autorun 模块。

    Returns:
        CardModule。
    """
    return build_module("codex_boot")


def persist_module() -> Any:
    """持久化 helper 模块。

    Returns:
        CardModule。
    """
    return build_module("codex_persist")
