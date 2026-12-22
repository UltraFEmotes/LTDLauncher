"""LTDSDK formats: original readers and writers for the data formats of Tomodachi Life: Living the Dream's romfs.

zs     zstd-compressed files (.zs; plain zstd frames, no dictionary in this game)
sarc   SARC archives (.sarc, .pack): name table, per-file alignment, byte-identical rebuild of an unchanged archive
msbt   MSBT messages (MsgStdBn): labels, attributes, text with control tags, as editable text and back

Nothing here contains or downloads game data: every function works on files the user dumped from their own copy.
Run with the project's bundled Python (native-test/upstream/deps/python), which has the zstandard module.
"""
__version__ = "0.1.0"
