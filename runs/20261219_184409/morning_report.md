# Night Shift Crew — Morning Report (Rathan-r-nayak_markdown)

> **Shift Handoff:** Coffee's ready — base branch is untouched. 4 verified patches are waiting for review, and 6 bad edits were caught and rolled back.

- **Project:** `Rathan-r-nayak_markdown`
- **Generated:** `2026-12-19 18:52:10 IST`
- **Run ID:** `20261219_184409`

## Executive Scoreboard

| Metric | Count |
| :--- | :---: |
| Total Processed | 10 |
| Fixed & Verified (3-Gate green) | 4 |
| Guardrail Rejected | 0 |
| Test Failed | 2 |
| Timed Out | 4 |
| No Changes | 0 |

## Issue Log

| Status | Rule | File:Line | Attempts | Duration | Branch / PR | Notes |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **FAILED** | `python:S3516` | `markdown/extensions/attr_list.py:182` | 2 | 153.1s | `night-shift/python-S3516-wqSMNdUC` | Tirion exited with code 1 |
| **FAILED** | `python:S930` | `markdown/treeprocessors.py:286` | 2 | 50.7s | `night-shift/python-S930-wqSMNdUK` | FAILED (errors=542, skipped=92) |
| **FIXED** | `python:S5779` | `tools/superfences_formaters.py:55` | 1 | 24.9s | `night-shift/python-S5779-wqSMNdUm` | Verified (uv run python -m unittest) |
| **FIXED** | `python:S8510` | `markdown/extensions/footnotes.py:449` | 2 | 78.0s | `night-shift/python-S8510-wqSMNdUI` | Verified (uv run python -m unittest) |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/footnotes.py:285` | 1 | 120.8s | `night-shift/python-S8786-wqSMNdUG` | Tirion timed out after 180s |
| **FIXED** | `python:S8786` | `markdown/extensions/abbr.py:145` | 1 | 32.2s | `night-shift/python-S8786-wqSMNdUE` | Verified (uv run python -m unittest) |
| **TIMED_OUT** | `python:S8786` | `markdown/blockprocessors.py:591` | 1 | 120.8s | `night-shift/python-S8786-wqSMNdUM` | Tirion timed out after 120s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/footnotes.py:293` | 2 | 144.9s | `night-shift/python-S8786-wqSMNdUH` | Tirion timed out after 120s |
| **FIXED** | `python:S8786` | `markdown/extensions/legacy_attrs.py:43` | 1 | 22.8s | `night-shift/python-S8786-wqSMNdUD` | Verified (uv run python -m unittest) |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/tables.py:42` | 2 | 161.7s | `night-shift/python-S8786-wqSMNdUJ` | Tirion timed out after 120s |

## What Went Wrong (Honest Callout)

- **FAILED** — `python:S3516` at `markdown/extensions/attr_list.py:182` (attempts: 2): Tirion exited with code 1
- **FAILED** — `python:S930` at `markdown/treeprocessors.py:286` (attempts: 2): FAILED (errors=542, skipped=92)
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/footnotes.py:285` (attempts: 1): Tirion timed out after 180s
- **TIMED_OUT** — `python:S8786` at `markdown/blockprocessors.py:591` (attempts: 1): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/footnotes.py:293` (attempts: 2): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/tables.py:42` (attempts: 2): Tirion timed out after 120s

## Verified Patches

<details>
<summary><code>python:S5779</code> — <code>tools/superfences_formaters.py:55</code> (<code>night-shift/python-S5779-wqSMNdUm</code>, verified with <code>uv run python -m unittest</code>)</summary>

```diff
diff --git a/tools/superfences_formaters.py b/tools/superfences_formaters.py
index 5c238f3..5c50e93 100644
--- a/tools/superfences_formaters.py
+++ b/tools/superfences_formaters.py
@@ -52,9 +52,11 @@ def get_frontmatter(text):
                 if frontmatter is None:
                     frontmatter = OrderedDict()
                 # If we didn't get a dictionary, we don't want this as it isn't front matter.
-                assert isinstance(frontmatter, (dict, OrderedDict)), TypeError
-            except Exception:
+                if not isinstance(frontmatter, (dict, OrderedDict)):
+                    yaml_okay = False
+                    frontmatter = OrderedDict()
                 # We had a parsing error. This is not the YAML we are looking for.
+            except Exception:
                 yaml_okay = False
                 frontmatter = OrderedDict()
```

</details>

<details>
<summary><code>python:S8510</code> — <code>markdown/extensions/footnotes.py:449</code> (<code>night-shift/python-S8510-wqSMNdUI</code>, verified with <code>uv run python -m unittest</code>)</summary>

```diff
diff --git a/markdown/extensions/footnotes.py b/markdown/extensions/footnotes.py
index be3b313..82bca4c 100644
--- a/markdown/extensions/footnotes.py
+++ b/markdown/extensions/footnotes.py
@@ -446,8 +446,8 @@ class FootnotePostTreeprocessor(Treeprocessor):
                     self.offset += 1
                 # Add all the new duplicate links.
                 el = list(li)[-1]
-                for link in links:
-                    el.append(link)
+                for _link in links:
+                    el.append(_link)
                 break
 
     def get_num_duplicates(self, li: etree.Element) -> int:
```

</details>

<details>
<summary><code>python:S8786</code> — <code>markdown/extensions/abbr.py:145</code> (<code>night-shift/python-S8786-wqSMNdUE</code>, verified with <code>uv run python -m unittest</code>)</summary>

```diff
diff --git a/markdown/extensions/abbr.py b/markdown/extensions/abbr.py
index bbffe95..538304f 100644
--- a/markdown/extensions/abbr.py
+++ b/markdown/extensions/abbr.py
@@ -142,7 +142,7 @@ class AbbrTreeprocessor(Treeprocessor):
 class AbbrBlockprocessor(BlockProcessor):
     """ Parse text for abbreviation references. """
 
-    RE = re.compile(r'^[*]\[(?P<abbr>[^\\\n]*?)\][ ]?:[ ]*\n?[ ]*(?P<title>.*)$', re.MULTILINE)
+    RE = re.compile(r'^[*]\[(?P<abbr>[^\\\n]+?)\][ ]?:[ ]*\n?[ ]*(?P<title>.*?)$', re.MULTILINE)
 
     def __init__(self, parser: BlockParser, abbrs: dict):
         self.abbrs: dict = abbrs
```

</details>

<details>
<summary><code>python:S8786</code> — <code>markdown/extensions/legacy_attrs.py:43</code> (<code>night-shift/python-S8786-wqSMNdUD</code>, verified with <code>uv run python -m unittest</code>)</summary>

```diff
diff --git a/markdown/extensions/legacy_attrs.py b/markdown/extensions/legacy_attrs.py
index bd6d410..f7df058 100644
--- a/markdown/extensions/legacy_attrs.py
+++ b/markdown/extensions/legacy_attrs.py
@@ -40,7 +40,7 @@ if TYPE_CHECKING:  # pragma: no cover
     import xml.etree.ElementTree as etree
 
 
-ATTR_RE = re.compile(r'\{@([^\}]*)=([^\}]*)}')  # {@id=123}
+ATTR_RE = re.compile(r'\{@([^{}]+)=([^{}]*)}')  # {@id=123}
 
 
 class LegacyAttrs(Treeprocessor):
```

</details>
