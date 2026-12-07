// Aides de mise en page du dossier technique (bibliothèque `docx`). Contenu : build_dossier.cjs.
const fs = require('fs');
const d = require('docx');
const { Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle, AlignmentType, HeadingLevel, ImageRun, LevelFormat, PageBreak } = d;

const FONT = 'Calibri';
const INK = '172033';
const ACC = '4B2BD6';
const WIDTH = 9638; // A4 (11906) moins deux marges de 2 cm (1134)

const run = (text, o = {}) => new TextRun({ text, font: FONT, size: o.size ?? 21, bold: o.bold, italics: o.italics, color: o.color });

/** Texte avec **gras** et `code` en ligne. */
function rich(text, base = {}) {
  const out = [];
  for (const part of text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)/g)) {
    if (!part) continue;
    if (part.startsWith('**')) out.push(run(part.slice(2, -2), { ...base, bold: true }));
    else if (part.startsWith('*') && part.endsWith('*') && part.length > 2) out.push(run(part.slice(1, -1), { ...base, italics: true }));
    else if (part.startsWith('`')) out.push(new TextRun({ text: part.slice(1, -1), font: 'Consolas', size: (base.size ?? 21) - 1, color: '3B2F8F' }));
    else out.push(run(part, base));
  }
  return out;
}

const p = (text, o = {}) => new Paragraph({ children: rich(text, o), spacing: { after: o.after ?? 120, line: 276 }, alignment: o.align ?? AlignmentType.LEFT, keepNext: o.keepNext });
const h1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text, font: FONT, size: 34, bold: true, color: INK })], spacing: { before: 360, after: 160 }, keepNext: true });   // pas de saut de page forcé avant chaque chapitre : le dossier doit tenir dans la longueur demandée (15 à 25 pages)
const h1n = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text, font: FONT, size: 34, bold: true, color: INK })], spacing: { before: 360, after: 160 }, keepNext: true });
const h2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text, font: FONT, size: 26, bold: true, color: ACC })], spacing: { before: 240, after: 100 }, keepNext: true });
const h3 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun({ text, font: FONT, size: 22, bold: true, color: INK })], spacing: { before: 160, after: 80 }, keepNext: true });
const bullets = (items) => items.map((t) => new Paragraph({ numbering: { reference: 'bul', level: 0 }, children: rich(t), spacing: { after: 60, line: 264 } }));
const spacer = (after = 120) => new Paragraph({ children: [], spacing: { after } });

const border = { style: BorderStyle.SINGLE, size: 4, color: 'C8CDE0' };
const borders = { top: border, bottom: border, left: border, right: border };

function table(headers, rows, widths) {
  const total = widths.reduce((a, b) => a + b, 0);
  const cell = (text, w, head) => new TableCell({
    width: { size: w, type: WidthType.DXA }, borders,
    shading: head ? { type: ShadingType.CLEAR, fill: '172033', color: 'auto' } : undefined,
    margins: { top: 60, bottom: 60, left: 90, right: 90 },
    children: String(text).split('\n').map((line) => new Paragraph({ children: rich(line, { size: 18, bold: head, color: head ? 'FFFFFF' : undefined }), spacing: { after: 20 } })),
  });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, cantSplit: true, children: headers.map((h, i) => cell(h, widths[i], true)) }),
      ...rows.map((r) => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, widths[i], false)) }))],
  });
}

function pngSize(file) {
  const b = fs.readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
}

/** Figure centrée, largeur en cm (≤ 16,9 cm), avec légende numérotée à la main. */
function figure(file, widthCm, caption) {
  const { w, h } = pngSize(file);
  const px = Math.round((widthCm / 2.54) * 96);
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, keepNext: true,
      children: [new ImageRun({ type: 'png', data: fs.readFileSync(file), transformation: { width: px, height: Math.round(px * h / w) }, altText: { title: caption, description: caption, name: caption } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 }, children: [run(caption, { size: 17, italics: true, color: '566176' })] }),
  ];
}

module.exports = { d, run, rich, p, h1, h1n, h2, h3, bullets, spacer, table, figure, WIDTH, FONT, INK, ACC, PageBreak, Paragraph, TextRun, AlignmentType, LevelFormat };
