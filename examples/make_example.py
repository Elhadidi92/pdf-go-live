"""Build examples/example-package.pdf: a synthetic 8-page tender package (spec, BOQ, minutes, 5 drawing sheets).

Everything in it is invented for testing. Usage: python3 make_example.py [out.pdf]
"""
import sys
from reportlab.lib.pagesizes import A4, A3, landscape
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle, Frame
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors

out = sys.argv[1] if len(sys.argv) > 1 else 'example-package.pdf'
c = canvas.Canvas(out, pagesize=A4)
c.setTitle('Sample Office Building: structural steel package (synthetic)')
st = getSampleStyleSheet(); body = st['BodyText']; body.fontSize = 10; body.leading = 14
h1 = st['Heading1']; h2 = st['Heading2']
PROJECT = 'SAMPLE OFFICE BUILDING'

def text_page(story, footer):
    W, H = A4
    Frame(56, 60, W - 112, H - 110, showBoundary=0).addFromList(story, c)
    c.setFont('Helvetica', 8); c.drawString(56, 36, footer); c.drawRightString(W - 56, 36, 'Synthetic test document')
    c.showPage()

P = lambda t, s=body: Paragraph(t, s)

# ---- page 1: specification
text_page([
    P('Section 05 12 00 Structural Steel Framing', h1),
    P('1. General', h2),
    P('This section covers the supply, fabrication and erection of structural steel framing for the Sample Office Building, including connections, bolts and shop-applied coatings.'),
    P('2. Materials', h2),
    P('Steel shall comply with BS EN 10025-2 grade S355JR unless noted otherwise on the drawings. Bolts shall be grade 8.8 to BS EN 14399. Execution class shall be EXC2 to BS EN 1090-2.'),
    P('3. Submittals', h2),
    P('The Contractor shall submit shop drawings for approval at least 21 days before fabrication starts. No fabrication shall begin on any member until its shop drawing is approved.'),
    P('The Contractor shall submit mill certificates for all steel delivered to site before erection of that steel.'),
    P('Welding procedure specifications shall be submitted for acceptance before any shop or site welding.'),
    P('The Contractor shall submit a method statement for erection at least 14 days before site work begins, showing how the frame is kept stable during erection.'),
    P('A fire protection coating schedule shall be submitted before any steel leaves the shop.'),
    P('4. Execution', h2),
    P('Tolerances shall be to BS EN 1090-2. Surfaces shall be blast cleaned to Sa 2½ before coating. Any deviation from the approved shop drawings shall be reported to the Engineer within 2 working days.'),
], f'{PROJECT} · Specification · Section 05 12 00 · Page 1')

# ---- page 2: bill of quantities (ruled table; line 2.3 deliberately does not add up)
rows = [['Item', 'Description', 'Unit', 'Qty', 'Rate', 'Amount'],
        ['', 'Bill 2 Concrete', '', '', '', ''],
        ['2.1', 'Blinding concrete 50 mm', 'm2', '420', '38', '15,960'],
        ['2.2', 'Concrete C40/50 to slabs', 'm3', '310', '520', '161,200'],
        ['2.3', 'Reinforcement B500B to slabs', 't', '58', '3,950', '219,100'],
        ['2.4', 'Formwork to slab soffits', 'm2', '1,240', '62', '76,880'],
        ['', 'Sub-total Bill 2', '', '', '', '473,140'],
        ['', 'Bill 3 Steelwork', '', '', '', ''],
        ['3.1', 'S355 universal beams', 't', '64', '6,800', '435,200'],
        ['3.2', 'S355 universal columns', 't', '28', '6,900', '193,200'],
        ['3.3', 'Bolted connections grade 8.8', 'nr', '360', '95', '34,200'],
        ['3.4', 'Intumescent coating 60 min', 'm2', '1,850', '48', '88,800'],
        ['', 'Sub-total Bill 3', '', '', '', '751,400'],
        ['', 'Total carried to summary', '', '', '', '1,224,540']]
t = Table(rows, colWidths=[36, 200, 36, 50, 56, 80])
t.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.6, colors.black), ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold'),
                       ('FONT', (1, 1), (1, 1), 'Helvetica-Bold'), ('FONT', (1, 7), (1, 7), 'Helvetica-Bold'),
                       ('ALIGN', (3, 0), (-1, -1), 'RIGHT'), ('FONTSIZE', (0, 0), (-1, -1), 9)]))
text_page([P('Bill of Quantities: Bill 2 Concrete and Bill 3 Steelwork', h1),
           P('Rates include labour, plant and materials. Amounts in USD.'), t], f'{PROJECT} · Bill of Quantities · Page 2')

# ---- page 3: minutes
act = Table([['No.', 'Action', 'By', 'Due', 'Status'],
             ['7.1', 'Issue revised Level 2 framing plan with trimmer beams at the stair opening', 'AB', '04/06/2026', 'Open'],
             ['7.2', 'Confirm fire rating of exposed steel to the roof plant deck', 'CD', '11/06/2026', 'Open'],
             ['7.3', 'Return comments on connection design calculations', 'Engineer', '30/05/2026', 'Closed'],
             ['7.4', 'Submit erection method statement for review', 'Contractor', '14/06/2026', 'Open']],
            colWidths=[30, 250, 60, 66, 44])
act.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.6, colors.black), ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold'),
                         ('FONTSIZE', (0, 0), (-1, -1), 8.5), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
text_page([P('Minutes of Meeting No. 07: Structural Coordination', h1),
           P('Date: 28/05/2026. Present: Engineer, Contractor, steel fabricator, design team (AB, CD).'),
           P('1. Progress', h2),
           P('The Contractor reported that steel fabrication is two weeks behind the baseline programme because of late approval of connection details. The Engineer asked for a recovery plan within 7 days.'),
           P('2. Design', h2),
           P('The design team will revise the Level 2 framing plan to add trimmer beams around the stair opening. The fire rating of exposed roof steel is still to be confirmed.'),
           P('3. Actions', h2), act], f'{PROJECT} · Minutes of Meeting No. 07 · Page 3')

# ---- drawing sheets (A3 landscape, frame + title block)
def sheet(num, title, rev, scale, draw):
    c.setPageSize(landscape(A3)); W, H = landscape(A3)
    c.setLineWidth(2); c.rect(20, 20, W - 40, H - 40)
    tx, ty, tw, th = W - 300, 20, 280, 150
    c.setLineWidth(1); c.rect(tx, ty, tw, th)
    for y in (ty + 40, ty + 80, ty + 115): c.line(tx, y, tx + tw, y)
    c.line(tx + 180, ty, tx + 180, ty + 40); c.line(tx + 140, ty + 40, tx + 140, ty + 80)
    lab = lambda x, y, s: (c.setFont('Helvetica', 6), c.drawString(x, y, s))
    lab(tx + 6, ty + 140, 'PROJECT'); c.setFont('Helvetica-Bold', 10); c.drawString(tx + 6, ty + 122, PROJECT)
    lab(tx + 6, ty + 106, 'TITLE'); c.setFont('Helvetica-Bold', 11); c.drawString(tx + 6, ty + 88, title)
    lab(tx + 6, ty + 72, 'SCALE'); c.setFont('Helvetica', 9); c.drawString(tx + 6, ty + 52, scale)
    lab(tx + 146, ty + 72, 'DATE'); c.setFont('Helvetica', 9); c.drawString(tx + 146, ty + 52, '20/05/2026')
    lab(tx + 6, ty + 32, 'DRAWING NO'); c.setFont('Helvetica-Bold', 18); c.drawString(tx + 6, ty + 8, num)
    lab(tx + 186, ty + 32, 'REV'); c.setFont('Helvetica-Bold', 18); c.drawString(tx + 186, ty + 8, rev)
    draw(W, H); c.showPage()

def notes(x, y, lines, size=8):
    c.setFont('Helvetica', size)
    for i, s in enumerate(lines): c.drawString(x, y - i * (size + 4), s)

def bubble(x, y, det, sh):
    c.setLineWidth(0.8); c.circle(x, y, 16); c.line(x - 16, y, x + 16, y)
    c.setFont('Helvetica-Bold', 9); c.drawCentredString(x, y + 4, det); c.setFont('Helvetica', 7); c.drawCentredString(x, y - 10, sh)

def grid_plan(W, H, stair=False):
    xs = [120 + i * 150 for i in range(6)]; ys = [200 + j * 140 for j in range(4)]
    c.setDash(6, 3); c.setLineWidth(0.4)
    for i, x in enumerate(xs): c.line(x, 160, x, 660); c.circle(x, 680, 10); c.setFont('Helvetica', 8); c.drawCentredString(x, 677, str(i + 1))
    for j, y in enumerate(ys): c.line(90, y, 900, y); c.circle(75, y, 10); c.drawCentredString(75, y - 3, 'ABCD'[j])
    c.setDash(); c.setLineWidth(1.6)
    for y in ys: c.line(xs[0], y, xs[-1], y)
    for x in xs: c.line(x, ys[0], x, ys[-1])
    c.setLineWidth(0.6)
    for x in xs:
        for y in ys: c.rect(x - 5, y - 5, 10, 10, fill=1)
    if stair:
        c.setDash(3, 2); c.rect(xs[2] + 20, ys[1] + 20, 110, 100); c.setDash(); c.setFont('Helvetica', 7); c.drawString(xs[2] + 40, ys[1] + 66, 'STAIR OPENING')

sheet('S-001', 'GENERAL NOTES', 'B', 'NTS', lambda W, H: notes(60, H - 70, [
    'GENERAL NOTES',
    '1. ALL DIMENSIONS ARE IN MILLIMETRES UNLESS NOTED OTHERWISE.',
    '2. DO NOT SCALE FROM THIS DRAWING.',
    '3. ALL STEEL GRADE S355JR TO BS EN 10025-2 UNLESS NOTED OTHERWISE.',
    '4. ALL BOLTS GRADE 8.8 TO BS EN 14399.',
    '5. EXECUTION CLASS EXC2 TO BS EN 1090-2.',
    '6. THE CONTRACTOR SHALL SUBMIT SHOP DRAWINGS FOR APPROVAL 28 DAYS BEFORE FABRICATION.',
    '7. FIRE PROTECTION: 60 MINUTES INTUMESCENT COATING TO ALL EXPOSED STEEL.',
    '8. FOR CONNECTION DETAILS SEE S-501.'], 10))

def plan(level, stair):
    def d(W, H):
        grid_plan(W, H, stair)
        notes(60, 120, ['ALL STEEL GRADE S355JR UNLESS NOTED OTHERWISE. BOLTS GRADE 8.8.',
                        'FOR TYPICAL BEAM TO COLUMN CONNECTION SEE DETAIL 3/S-501.'], 9)
        bubble(940, 480, '3', 'S-501'); bubble(940, 380, '1', 'S-501')
        if stair: bubble(940, 280, '2', 'S-502')
        c.setFont('Helvetica-Bold', 12); c.drawString(120, 720, f'LEVEL {level} FRAMING PLAN')
    return d

sheet('S-101', 'LEVEL 1 FRAMING PLAN', 'B', '1:100', plan(1, False))
sheet('S-102', 'LEVEL 2 FRAMING PLAN', 'C', '1:100', plan(2, True))

def section(W, H):
    c.setLineWidth(1.6)
    for y in (200, 340, 480): c.line(120, y, 870, y)
    for x in (120, 270, 420, 570, 720, 870): c.line(x, 200, x, 480)
    c.setFont('Helvetica-Bold', 12); c.drawString(120, 720, 'SECTION A-A')
    bubble(940, 420, '1', 'S-501')
    notes(60, 120, ['FOR BASE PLATE DETAIL SEE 1/S-501.', 'TOP OF STEEL LEVELS TO ARCHITECT\'S DRAWINGS.'], 9)
sheet('S-301', 'SECTION A-A', 'A', '1:50', section)

def details(W, H):
    for i, (x, name) in enumerate([(80, 'COLUMN BASE PLATE'), (420, 'BEAM SPLICE'), (760, 'TYPICAL BEAM TO COLUMN CONNECTION')]):
        c.setLineWidth(1.2); c.rect(x, 300, 260, 300)
        c.line(x + 40, 360, x + 220, 360); c.line(x + 130, 360, x + 130, 560)
        c.setFont('Helvetica-Bold', 22); c.drawString(x, 250, str(i + 1))
        c.setFont('Helvetica', 8); c.drawString(x + 30, 256, name); c.drawString(x + 30, 244, 'SCALE 1:10')
sheet('S-501', 'CONNECTION DETAILS', 'A', '1:10', details)
c.save(); print('wrote', out)
