"""Print the part of CHANGELOG.md that belongs to one version.

    python .github/release_notes.py 0.14.0

The part runs from the heading "## 0.14.0" to the next "## " heading. No
such heading: nothing is printed and the exit code is 1, so that a release
is not made without notes.
"""
import sys

version = sys.argv[1]
lines = open("CHANGELOG.md", encoding="utf-8").read().splitlines()
try:
    start = lines.index("## " + version) + 1
except ValueError:
    sys.exit("CHANGELOG.md has no heading '## %s'" % version)
end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
text = "\n".join(lines[start:end]).strip()
if not text:
    sys.exit("CHANGELOG.md says nothing under '## %s'" % version)
print(text)
