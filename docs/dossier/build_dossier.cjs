// Assemble et écrit le dossier technique : docs/dossier/Dossier_technique_ReLoop_Market.docx
//   NODE_PATH=<dossier contenant node_modules/docx> node docs/dossier/build_dossier.cjs
// (la bibliothèque `docx` n'est pas une dépendance du projet : elle ne sert qu'à produire ce document ; `npm i docx` dans un dossier temporaire suffit).
const fs = require('fs');
const path = require('path');
const { d, run, p, spacer, h1n, WIDTH, FONT, INK, ACC, Paragraph, TextRun, AlignmentType, LevelFormat } = require('./dossier_lib.cjs');
const { Document, Packer, Header, Footer, PageNumber, TableOfContents, StyleLevel } = d;

const cover = [
  new Paragraph({ spacing: { before: 2400, after: 120 }, children: [new TextRun({ text: 'Projet final', font: FONT, size: 28, color: ACC, bold: true })] }),
  new Paragraph({ spacing: { after: 120 }, children: [new TextRun({ text: 'ReLoop Market', font: FONT, size: 76, bold: true, color: INK })] }),
  new Paragraph({ spacing: { after: 360 }, children: [new TextRun({ text: 'Plateforme data de vente de pièces de réemploi et de rapprochement avec les besoins de réparation', font: FONT, size: 30, color: INK })] }),
  new Paragraph({ spacing: { after: 120 }, border: { top: { style: d.BorderStyle.SINGLE, size: 12, color: ACC, space: 12 } }, children: [new TextRun({ text: 'Dossier technique', font: FONT, size: 32, bold: true, color: INK })] }),
  p('Mastère Spécialisé Data & Generative AI Engineering — Bloc 1, Fondations techniques', { size: 22 }),
  p('Stockage SQL et NoSQL · Data Lake et Lakehouse · Plateforme scalable et API · Temps réel', { size: 22 }),
  spacer(600),
  p("**Équipe** : à renseigner avant la remise (noms et rôles ; cette information n'est dans aucun fichier du dépôt)", { size: 22 }),
  p('**Version** : 8 décembre 2026 (annexes D, E et F : mises à jour)', { size: 22 }),
  p('**État** : prototype exécuté en local ; les entreprises, clients et données sont fictifs et synthétiques. Les limites et ce qui n\'est pas vérifié sont indiqués dans chaque section et récapitulés au chapitre 11.', { size: 20 }),
];

const toc = [
  new Paragraph({ pageBreakBefore: true, spacing: { after: 200 }, children: [new TextRun({ text: 'Sommaire', font: FONT, size: 34, bold: true, color: INK })] }),
  new TableOfContents('Sommaire', { hyperlink: true, headingStyleRange: '1-1' }),
];

const doc = new Document({
  creator: 'Équipe ReLoop Market', title: 'ReLoop Market — Dossier technique', description: 'Dossier technique du projet final',
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 34, bold: true, color: INK }, paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 26, bold: true, color: ACC }, paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 22, bold: true, color: INK }, paragraph: { spacing: { before: 160, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: { config: [{ reference: 'bul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1250, right: 1134, bottom: 1134, left: 1134 } }, titlePage: true },
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [run('ReLoop Market — Dossier technique', { size: 16, color: '566176' })] })] }), first: new Header({ children: [new Paragraph({ children: [] })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: ['Page ', PageNumber.CURRENT, ' / ', PageNumber.TOTAL_PAGES], font: FONT, size: 16, color: '566176' })] })] }), first: new Footer({ children: [new Paragraph({ children: [] })] }) },
    children: [...cover, ...toc, ...require('./dossier_part1.cjs')(), ...require('./dossier_part2.cjs')(), ...require('./dossier_part3.cjs')(), ...require('./dossier_part4.cjs')(), ...require('./dossier_part5.cjs')()],
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(__dirname, 'Dossier_technique_ReLoop_Market.docx');
  fs.writeFileSync(out, buf);
  console.log('écrit :', out, Math.round(buf.length / 1024), 'Ko');
});
