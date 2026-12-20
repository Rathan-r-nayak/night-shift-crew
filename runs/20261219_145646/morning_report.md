# Night Shift Crew — Morning Report (Rathan-r-nayak_markdown)

> **Shift Handoff:** Coffee's ready — base branch is untouched. 3 verified patches are waiting for review, and 3 bad edits were caught and rolled back.

- **Project:** `Rathan-r-nayak_markdown`
- **Generated:** `2026-12-19 15:01:03 IST`
- **Run ID:** `20261219_145646`

## Executive Scoreboard

| Metric | Count |
| :--- | :---: |
| Total Processed | 6 |
| Fixed & Verified (3-Gate green) | 3 |
| Guardrail Rejected | 0 |
| Test Failed | 2 |
| Timed Out | 1 |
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

## What Went Wrong (Honest Callout)

- **FAILED** — `python:S3516` at `markdown/extensions/attr_list.py:182` (attempts: 2): Tirion exited with code 1
- **FAILED** — `python:S930` at `markdown/treeprocessors.py:286` (attempts: 2): FAILED (errors=542, skipped=92)
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/footnotes.py:285` (attempts: 1): Tirion timed out after 180s

## Verified Patches

<details>
<summary><code>python:S5779</code> — <code>tools/superfences_formaters.py:55</code> (`night-shift/python-S5779-wqSMNdUm`, verified with <code>uv run python -m unittest</code>)</summary>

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
<summary><code>python:S8510</code> — <code>markdown/extensions/footnotes.py:449</code> (`night-shift/python-S8510-wqSMNdUI`, verified with <code>uv run python -m unittest</code>)</summary>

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
<summary><code>python:S8786</code> — <code>markdown/extensions/abbr.py:145</code> (`night-shift/python-S8786-wqSMNdUE`, verified with <code>uv run python -m unittest</code>)</summary>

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
