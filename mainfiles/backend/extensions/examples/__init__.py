"""Worked example extensions (SG-0172, D-EXT-2).

Extensions shipped with Sangam live here. Each one is ordinary shipped
source, loaded by import — there is no dynamic loading from untrusted
sources and no marketplace. An extension must import only from the
public surface declared in ``backend.extensions.contract``; the guard
test ``tests/test_extension_contract.py`` AST-scans this package and
fails on any hidden internal import.
"""
