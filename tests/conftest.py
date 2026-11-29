"""Make the integration importable for the tests.

These tests need Home Assistant installed (the integration's modules import
it) but no running instance: they cover what can be checked without a
camera, the client's reading and writing of the camera's answers above all.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
