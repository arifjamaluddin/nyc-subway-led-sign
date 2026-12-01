"""Build the dot-matrix surf map print (SVG + PDF + PNG preview)."""
import json, math, sys
from shapely.geometry import shape, box, Point
from shapely.ops import unary_union
from shapely.prepared import prep
import cairosvg

OUT = sys.argv[1]
W_IN, H_IN = 25.5, 7.75                 # matches the sign's width
LON0, LON1, LAT0, LAT1 = -166.0, 4.0, 12.0, 55.0
DPI = 100                               # SVG user units per inch
MARGIN = 0.35                           # inches of plain border for the frame lip
SPACING = 0.12                          # inches between map dots

SPOTS = [  # name, region, lat, lon, label side
    ("ROCKAWAY", "QUEENS, NY", 40.580, -73.800, "right"),
    ("ALA MOANA", "OʻAHU, HI", 21.280, -157.850, "right"),
    ("TAGHAZOUT", "MOROCCO", 30.545, -9.715, "left"),
    ("DANA POINT", "CALIFORNIA", 33.465, -117.720, "left"),
    ("ST. JOSEPH", "MICHIGAN", 42.115, -86.500, "left"),
]

land = unary_union([shape(f["geometry"]) for f in json.load(open("land50.geojson"))["features"]])
lakes = unary_union([shape(f["geometry"]) for f in json.load(open("lakes50.geojson"))["features"]])
area = box(LON0, LAT0, LON1, LAT1)
geo = land.intersection(area).difference(lakes)
pgeo = prep(geo)

inner_w, inner_h = W_IN - 2 * MARGIN, H_IN - 2 * MARGIN
def xy(lat, lon):
    x = MARGIN + (lon - LON0) / (LON1 - LON0) * inner_w
    y = MARGIN + (LAT1 - lat) / (LAT1 - LAT0) * inner_h
    return x * DPI, y * DPI

cols, rows = int(inner_w / SPACING), int(inner_h / SPACING)
dlon, dlat = (LON1 - LON0) / cols, (LAT1 - LAT0) / rows
on = set()
for r in range(rows):
    for c in range(cols):
        lon, lat = LON0 + (c + .5) * dlon, LAT1 - (r + .5) * dlat
        cell = box(lon - dlon / 2, lat - dlat / 2, lon + dlon / 2, lat + dlat / 2)
        if pgeo.intersects(cell) and geo.intersection(cell).area > 0.3 * cell.area:
            on.add((r, c))
# small islands (Hawaii) would fall between dots: light their cell anyway
parts = geo.geoms if hasattr(geo, "geoms") else [geo]
for p in parts:
    if p.area < dlon * dlat * 0.3:
        cx, cy = p.centroid.x, p.centroid.y
        on.add((int((LAT1 - cy) / dlat), int((cx - LON0) / dlon)))

spot_cells = {(int((LAT1 - la) / dlat), int((lo - LON0) / dlon)) for _, _, la, lo, _ in SPOTS}

W, H = W_IN * DPI, H_IN * DPI
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W_IN}in" height="{H_IN}in" viewBox="0 0 {W:.0f} {H:.0f}">',
       f'<rect width="{W:.0f}" height="{H:.0f}" fill="#0B0D10"/>']
# faint ocean grid dots, then land dots
step = SPACING * DPI
for r in range(rows):
    for c in range(cols):
        x, y = (MARGIN + (c + .5) * SPACING) * DPI, (MARGIN + (r + .5) * SPACING) * DPI
        if (r, c) in on:
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{step*0.36:.2f}" fill="#C9B48A"/>')
        elif (r + c) % 2 == 0:
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{step*0.12:.2f}" fill="#1C2129"/>')

# latitude ticks along the left edge
for lat in (20, 30, 40, 50):
    x, y = xy(lat, LON0)
    svg.append(f'<text x="{x+6:.0f}" y="{y+4:.0f}" font-family="DejaVu Sans Mono" font-size="9" fill="#4A5361">{lat}°N</text>')

for name, region, lat, lon, side in SPOTS:
    x, y = xy(lat, lon)
    # drill target: the LED pokes through the center
    svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="15" fill="none" stroke="#FFFFFF" stroke-width="1.2" opacity=".85"/>')
    svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="#FFFFFF"/>')
    svg.append(f'<line x1="{x-3:.1f}" y1="{y:.1f}" x2="{x+3:.1f}" y2="{y:.1f}" stroke="#0B0D10" stroke-width="1"/>'
               f'<line x1="{x:.1f}" y1="{y-3:.1f}" x2="{x:.1f}" y2="{y+3:.1f}" stroke="#0B0D10" stroke-width="1"/>')
    ns = f'{abs(lat):.2f}°{"N" if lat >= 0 else "S"}  {abs(lon):.2f}°{"W" if lon < 0 else "E"}'
    anchor, dx = ("start", 24) if side == "right" else ("end", -24)
    region_line = f"{region} · {ns}"
    bw = max(len(name) * 12.2, len(region_line) * 7.35) + 16
    bx = x + dx - 8 if side == "right" else x + dx - bw + 8
    svg.append(f'<rect x="{bx:.0f}" y="{y-20:.0f}" width="{bw:.0f}" height="42" rx="4" fill="#0B0D10" opacity=".88"/>')
    svg.append(f'<text x="{x+dx:.0f}" y="{y-2:.0f}" text-anchor="{anchor}" font-family="DejaVu Sans Mono" font-weight="bold" font-size="17" letter-spacing="2" fill="#FFFFFF">{name}</text>')
    svg.append(f'<text x="{x+dx:.0f}" y="{y+15:.0f}" text-anchor="{anchor}" font-family="DejaVu Sans Mono" font-size="10.5" letter-spacing="1" fill="#8E99A8">{region_line}</text>')

# title block, lower left over the Pacific
tx, ty = MARGIN * DPI + 14, H - MARGIN * DPI - 50
svg.append(f'<text x="{tx:.0f}" y="{ty:.0f}" font-family="DejaVu Sans Mono" font-weight="bold" font-size="30" letter-spacing="8" fill="#FFFFFF">SURFED</text>')
svg.append(f'<text x="{tx:.0f}" y="{ty+22:.0f}" font-family="DejaVu Sans Mono" font-size="11" letter-spacing="2" fill="#8E99A8">EACH LIGHT SHOWS TODAY’S SURF THERE</text>')
legend = [("#E63C28", "POOR"), ("#FF8C00", ""), ("#F5CD14", "FAIR"), ("#3CC85A", "GOOD"), ("#28AAFF", "EPIC")]
for i, (col, lab) in enumerate(legend):
    lx = tx + i * 46
    svg.append(f'<rect x="{lx:.0f}" y="{ty+32:.0f}" width="40" height="6" fill="{col}"/>')
    if lab:
        svg.append(f'<text x="{lx:.0f}" y="{ty+52:.0f}" font-family="DejaVu Sans Mono" font-size="9" fill="#8E99A8">{lab}</text>')
svg.append("</svg>")
data = "\n".join(svg)
open(f"{OUT}/surf-map-print.svg", "w").write(data)
cairosvg.svg2pdf(bytestring=data.encode(), write_to=f"{OUT}/surf-map-print.pdf")
cairosvg.svg2png(bytestring=data.encode(), write_to=f"{OUT}/surf-map-preview.png", output_width=1600)
print("dots", len(on), "of", rows * cols, "grid", cols, "x", rows)
for name, _, lat, lon, _ in SPOTS:
    x, y = xy(lat, lon)
    print(f"{name}: {x/DPI:.2f} in from left, {y/DPI:.2f} in from top")
