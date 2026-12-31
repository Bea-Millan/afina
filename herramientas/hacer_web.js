// Saca de www/ el editor de partituras para el ordenador: la misma página, con <html data-web>, que
// esconde el micro y el juego. Lo deja en web/ (fuera del repo), listo para publicar o abrir en un navegador.
//
//   node herramientas/hacer_web.js
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..'), out = path.join(root, 'web');
fs.rmSync(out, { recursive: true, force: true });
fs.cpSync(path.join(root, 'www'), out, { recursive: true });
fs.rmSync(path.join(out, 'sincro.js')); // solo sirve para las grabaciones, que en la web no están

let html = fs.readFileSync(path.join(out, 'index.html'), 'utf8');
const put = (from, to) => {
  if (html.split(from).length !== 2) throw new Error(`No encuentro (o está repetido): ${from}`);
  html = html.replace(from, () => to);
};
put('<html lang="es">', '<html lang="es" data-web>');
put('<title>Afina</title>', `<title>Editor de partituras de Afina</title>
<meta name="robots" content="noindex">
<meta name="claude:search" content="Editor de partituras de violín en español. Se añade un MusicXML o un archivo sacado de la app Afina, se corrigen notas, ritmo, compases y posición de la mano sobre el pentagrama, con ratón o teclado, se escucha y se descarga. Fondo azul noche con botones violeta. También: editor de música, notación musical, corregir partituras.">`);
put('Afina · versión de desarrollo', 'Afina · editor web');
fs.writeFileSync(path.join(out, 'index.html'), html);
