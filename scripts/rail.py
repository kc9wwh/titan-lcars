"""Regenerate static rail artwork from the bundled OFL Antonio fonts (fonttools)."""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

chrome = Path(__file__).resolve().parents[1] / 'profile/chrome'


def lettering(text, size, weight, right=False, left=8, right_edge=64):
    # SVG used as CSS imagery cannot import the document's @font-face.
    with TTFont(chrome / f'fonts/Antonio-{weight}.ttf') as font:
        glyphs = font.getGlyphSet()
        scale = size / font['head'].unitsPerEm
        names = [font.getBestCmap()[ord(c)] for c in text]
        step = [(glyphs[n].width * scale + .06 * size) for n in names]
        x = right_edge - sum(step) if right else left
        pen = SVGPathPen(glyphs, ntos=lambda n: str(round(n, 2)))
        for name, advance in zip(names, step):
            glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, 0)))
            x += advance
        return pen.getCommands()


panels = [('HISTORY', '#1C3C55', '#F3F4F7'), ('MARKS', '#70778F', '#000'),
          ('TABS', '#FF977B', '#000'), ('SYNC', '#52596E', '#F3F4F7')]
# Each fourth includes its trailing five-pixel transparent gap, including the last.
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="72" height="100%">']
for i, (name, bg, fg) in enumerate(panels):
    code = f'03-170{i+1}'
    svg.append(f'''<svg y="{25*i}%" width="72" height="25%" fill="{fg}">
<title>{code} {name}</title>
<rect width="72" height="100%" transform="translate(0 -5)" fill="{bg}"/>
<path transform="translate(0 15)" d="{lettering(code, 10, 'Regular')}"/>
<svg y="100%" overflow="visible"><path transform="translate(0 -11)" d="{lettering(name, 13, 'Bold', True)}"/></svg>
</svg>''')
(chrome / 'rail.svg').write_text('\n'.join(svg) + '\n</svg>\n')

# The slim rail keeps all four panels. Small horizontal codes and vertical names
# fit the 20px column without dropping the lettering at narrow window widths.
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="20" height="100%">']
for i, (name, bg, fg) in enumerate(panels):
    code = f'03-170{i+1}'
    svg.append(f'''<svg y="{25*i}%" width="20" height="25%" fill="{fg}">
<title>{code} {name}</title>
<rect width="20" height="100%" transform="translate(0 -5)" fill="{bg}"/>
<path transform="translate(0 9)" d="{lettering(code, 6, 'Regular', True, right_edge=20)}"/>
<svg y="100%" overflow="visible"><path transform="translate(15 -8) rotate(-90)" d="{lettering(name, 10, 'Bold', left=0)}"/></svg>
</svg>''')
(chrome / 'rail-narrow.svg').write_text('\n'.join(svg) + '\n</svg>\n')
