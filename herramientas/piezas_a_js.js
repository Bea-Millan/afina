// Convierte las partituras de dominio público de piezas/ en www/piezas.js, que es lo que lee la app.
// Usa el mismo lector de MusicXML que la app (parseScore, en www/index.html), dentro de Chromium.
//
//   node herramientas/piezas_a_js.js      (necesita Playwright con Chromium)
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

// Orden en la lista de la app.
const PIECES = [
  'martini-gavota', 'bach-bourree', 'seitz-concierto-2-mov-3', 'seitz-concierto-5-mov-1',
  'seitz-concierto-5-mov-3', 'vivaldi-la-menor-mov-1', 'vivaldi-la-menor-mov-2', 'vivaldi-la-menor-mov-3',
  'vivaldi-sol-menor-mov-1', 'vivaldi-sol-menor-mov-2', 'vivaldi-sol-menor-mov-3',
  'handel-sonata-fa-1', 'handel-sonata-fa-2', 'handel-sonata-fa-3', 'handel-sonata-fa-4',
  'handel-sonata-re-1', 'handel-sonata-re-2', 'handel-sonata-re-3', 'handel-sonata-re-4', 'fiocco-allegro',
  'dittersdorf-danza-alemana', 'bach-doble-mov-1',
];
const root = path.join(__dirname, '..');

(async () => {
  const html = fs.readFileSync(path.join(root, 'www/index.html'), 'utf8');
  const end = html.lastIndexOf('})();\n</script>');
  if (end < 0) throw new Error('No encuentro el final del código en www/index.html');
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    // Una página servida (y no about:blank), para que la app pueda usar localStorage.
    await page.route('http://afina.test/**', (r) => (r.request().url() === 'http://afina.test/'
      ? r.fulfill({ contentType: 'text/html; charset=utf-8', body: `${html.slice(0, end)}window.leer = parseScore; window.formato = PIECE_FORMAT;\n${html.slice(end)}` })
      : r.fulfill({ status: 404, body: '' })));
    await page.goto('http://afina.test/');
    const lines = [];
    for (const id of PIECES) {
      const xml = fs.readFileSync(path.join(root, 'piezas', `${id}.musicxml`), 'utf8');
      const pieces = await page.evaluate(({ id, xml }) => {
        const { title, parts } = window.leer(xml);
        // Si hay varios violines, cada uno es una pieza y los demás van de fondo: «Concierto…, violín 1 · Bach».
        const [work, author] = title.split(' · ');
        return parts.map(({ name, text, play, score, back }, i) => ({
          id: parts.length > 1 ? `${id}-${i + 1}` : id,
          name: parts.length > 1 ? `${work}, ${name.toLowerCase()} · ${author}` : title,
          text, play, score, back, format: window.formato,
        }));
      }, { id, xml });
      for (const piece of pieces) {
        lines.push(JSON.stringify(piece));
        console.log(`${piece.name}: ${piece.score.length} compases, ${piece.text.split(' ').length} notas`);
      }
    }
    fs.writeFileSync(path.join(root, 'www/piezas.js'),
      `// Hecho con herramientas/piezas_a_js.js a partir de piezas/. No se edita a mano.\nwindow.PIEZAS = [\n${lines.join(',\n')},\n];\n`);
  } finally {
    await browser.close();
  }
})();
