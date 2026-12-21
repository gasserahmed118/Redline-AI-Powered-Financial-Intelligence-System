"""One-shot patch for PDF findings section."""
import pathlib

path = pathlib.Path(r"k:\gen_ai.final\backend\app\services\pdf_report.py")
content = path.read_text(encoding="utf-8")

# Replace the findings rendering block
old_block = []
lines = content.split("\n")
start = None
end = None
for i, line in enumerate(lines):
    if "for finding in findings[:8]:" in line and start is None:
        start = i
    if start is not None and "story.append(Spacer(1, 10))" in line and i > start + 5:
        end = i + 1
        break

if start is None or end is None:
    print("Could not find findings block")
    exit(1)

indent = "        "
new_block = f"""{indent}for finding in findings[:8]:
{indent}    if finding.fact_or_inference == "fact":
{indent}        label = "Verified fact" if finding.status == "verified" else "Fact"
{indent}        status_display = finding.status
{indent}    else:
{indent}        label = "Source-supported inference"
{indent}        status_display = "analyst interpretation"
{indent}    cat_display = _friendly_category(finding.category) if finding.category else ""
{indent}    block = [
{indent}        Paragraph(_esc(finding.title), styles["h2"]),
{indent}        Paragraph(
{indent}            f"{{label}}  \\u00b7  {{status_display}}  \\u00b7  {{finding.confidence}} confidence"
{indent}            + (f"  \\u00b7  {{_esc(cat_display)}}" if cat_display else ""),
{indent}            styles["small"],
{indent}        ),
{indent}        Paragraph(_esc(finding.body), styles["body"]),
{indent}    ]
{indent}    if finding.excerpt:
{indent}        block.append(Paragraph(f"\\u201c{{_esc(finding.excerpt)}}\\u201d", styles["quote"]))
{indent}    if finding.why_it_matters:
{indent}        wim_label = "Why it matters (interpretation)" if finding.fact_or_inference == "inference" else "Why it matters"
{indent}        block.append(
{indent}            Paragraph(
{indent}                f"<i>{{wim_label}}:</i> {{_esc(finding.why_it_matters)}}",
{indent}                styles["small"],
{indent}            )
{indent}        )
{indent}    story.append(_card(block, width))
{indent}    story.append(Spacer(1, 10))"""

lines[start:end] = new_block.split("\n")
path.write_text("\n".join(lines), encoding="utf-8")
print(f"Patched lines {start+1}-{end} with new findings block")
