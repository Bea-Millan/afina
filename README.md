# Afina

Entrenador de afinación para violín (Android). La app es una web (`www/index.html`, sin librerías) empaquetada con Capacitor.

Al abrirla, lo primero es afinar las cuatro cuerdas al aire (La, Re, Sol, Mi); después se elige la pieza. Una cuerda afinada se pone verde, pero la app no pasa a la siguiente hasta que la oye sonar.

## Compilar

Cada push a `main` compila el APK en GitHub Actions y lo publica en **Releases** como `Afina.apk`.

En local (Node 24, JDK 21 y Android SDK):

```
npm ci
npx cap sync android
cd android && ./gradlew assembleDebug
```

## Instalar en el móvil

1. En el móvil, abre la última Release del repo y descarga `Afina.apk`.
2. Ábrelo y permite «Instalar apps desconocidas» para el navegador o la app de Archivos.
3. Abre Afina y permite el micrófono.

Los APK firman siempre con la misma clave de depuración (`android/app/debug.keystore`), así que cada versión nueva se instala encima de la anterior.

## Los ajustes

«⚙️ Ajustes», arriba a la derecha, guarda lo que se elige una vez y vale para todas las piezas: la exigencia, el La de referencia, cuánto se mantiene cada nota, «De oído», la cuerda al aire, el bordón, la música por el altavoz, si se ven las cuerdas o la partitura y si se ve la posición de la mano. No sale mientras se toca. En la pantalla principal queda lo de cada pieza: cuál es, qué compases y cómo tocarla; añadir, corregir o quitar partituras está plegado debajo. La velocidad y el metrónomo están en la pantalla del concierto. El botón «atrás» del móvil cierra los ajustes.

## Añadir partituras

En la app, dentro de «🎼 Añadir y corregir partituras», «Añadir partitura» importa MusicXML (`.musicxml`, `.xml` o `.mxl`). Se guarda solo en el móvil. Se saltan los silencios, las notitas de adorno se piden muy cortas (y no bloquean si no se oyen) y las notas unidas con ligadura cuentan como una. Las notas guía del piano se quitan; si el archivo no las trae marcadas, se toman por piano las que suenan mientras otra voz está en silencio. En dobles cuerdas se muestran todas las notas y el micro puntúa la que cambia (si cambian varias, la más aguda).

Si la partitura tiene varias partes, se elige una al añadirla. Cada pentagrama cuenta como una parte, aunque dos violines compartan el mismo `<part>`, y las que se llaman igual se numeran de arriba abajo (Violín 1, Violín 2…). La mano izquierda del piano no se ofrece. Con «🎶 Que las otras partes suenen de fondo», «Escuchar» y «Concierto» tocan también las demás, todas con sonido de violín y más suaves, y los silencios largos duran lo que dice la partitura. En «Concierto» hacen falta auriculares, porque el micro oiría a los demás. En «Empezar» no suenan: ahí no hay reloj. Las partituras añadidas antes de esta opción no guardaron las otras partes: hay que añadirlas otra vez.

«🔊 Escuchar» toca la pieza elegida con notas grabadas de un violín y el ritmo y la velocidad de la partitura (90 negras por minuto si no la dice), con dobles cuerdas. Los silencios de más de 3 segundos se acortan. Mientras suena se ven la nota, el dedo y las cuerdas, deslizándose con el sonido: cada recuadro mide lo que dura su nota y los silencios son huecos. En el juego de afinar los recuadros miden lo mismo, pero la partitura espera a que la nota esté afinada. Las partituras importadas antes de que existiera el botón no guardaron el ritmo: hay que añadirlas otra vez.

### Las cuerdas o la partitura

En «⚙️ Ajustes», con «Qué se ve», se elige entre las cuatro cuerdas, con recuadros que miden lo que dura cada nota, y la partitura en pentagrama. Las dos valen para «Empezar», «Concierto» y «Escuchar». El pentagrama se dibuja en la propia app a partir del MusicXML: notas, silencios, alteraciones, ligaduras, dobles cuerdas, adornos, trinos, staccato, arcos, repeticiones y casillas de 1.ª y 2.ª vez. No salen matices ni números de dedo. Las partituras importadas antes de la versión 14 no guardaron lo necesario: hay que añadirlas otra vez.

Las notas de violín de `www/violin` vienen de [VSCO 2 Community Edition](https://versilian-studios.com/vsco-community/) (Versilian Studios), editadas en [tonejs-instruments](https://github.com/nbrosowsky/tonejs-instruments) (N. P. Brosowsky, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)) y aquí recortadas, afinadas e igualadas de volumen.

Los símbolos musicales son de la fuente [Bravura](https://github.com/steinbergmedia/bravura), © Steinberg Media Technologies GmbH, con licencia SIL OFL 1.1.

### Corregir una partitura o escribir una nueva

«✏️ Corregir esta partitura» abre la pieza elegida en un editor. Se toca una nota en el pentagrama y se cambia con los botones: altura, alteración, figura, puntillo, tresillo, silencio, ligadura de unión, notita de adorno, doble cuerda, trino, staccato y arco (abajo o arriba). En «Compás» se añaden, copian o borran compases, y se cambian la armadura, el compás, las repeticiones y las casillas de 1.ª y 2.ª vez; en «Pieza», el nombre y la velocidad. Los compases en los que sobra o falta tiempo salen en rojo. «🔊 Oír» toca desde el compás elegido.

Una partitura importada se corrige sobre sí misma. Las obras y ejemplos que vienen con la app no se tocan: se guarda una copia en «Mis partituras». Si la partitura trae otras partes de fondo, se mueven con los compases, pero el editor no las cambia. Lo que se estaba editando se guarda solo, por si Android cierra la app. No se editan ligaduras de expresión, matices ni números de dedo.

«📝 Escribir una nueva» empieza con ocho compases vacíos. Con «＋ Detrás» se va escribiendo, y al llenar un compás se pasa al siguiente.

### Editar en el ordenador y pasar partituras

`node herramientas/hacer_web.js` saca de `www/` el editor para el ordenador y lo deja en `web/`: es la misma página con `<html data-web>`, que esconde el micro y el juego (`appOnly`), pone lo suyo (`webOnly`) y añade teclado. `.github/workflows/web.yml` lo publica en GitHub Pages cada vez que cambia `www/` en `main`. Lo puede abrir cualquiera que tenga el enlace (lleva `noindex`, para que no salga en los buscadores), pero las partituras de cada uno se quedan en su navegador.

«📤 Pasar al ordenador» en la app (menú «Compartir» de Android, `CompartirPlugin.java`) y «💾 Descargar» en la web sacan un `.json` con las piezas tal como se guardan, así que no se pierden correcciones, posiciones ni las otras partes. Se abre en el otro lado con «Añadir partitura». Si ya hay una con el mismo nombre y es distinta, pregunta antes de cambiarla. Las grabaciones del acompañamiento no van en el archivo: se quedan donde estaban y, si cambian los tiempos, se casan otra vez solas.

Las preguntas de sí o no usan `ask()`, no `confirm()`, que en la página publicada no funciona.

### Sacar una partitura en PDF

«📄 Sacar en PDF», en la app y en el editor del ordenador, hace un PDF en A4 de la pieza elegida con la posición de la mano debajo de las notas, los números de dedo y, si el MusicXML los trae, los matices, reguladores, acentos, calderones, armónicos y palabras como «Allegro» o «sul G». Esto último solo sale en el PDF (campos `w` y `n` de `score`), no en la pantalla. Usa el mismo dibujo que la partitura de la app (`drawLine`) y lo pasa a PDF sin librerías (`svgToPdf`, `makePdf`): si el dibujo empieza a usar una marca SVG nueva, hay que enseñársela a `svgToPdf`. Las posiciones salen aunque en los ajustes estén quitadas. Las partituras añadidas antes de esta opción no guardaron los matices: hay que añadirlas otra vez.

### La posición de la mano

Si la partitura tiene posiciones, al tocar se ve en cuál va cada parte: una tira de color a la izquierda de las cuerdas o, en la partitura, un corchete «[» delante de la primera nota de cada posición con su número romano debajo del pentagrama, y un aviso al cambiar. Vale hasta el corchete siguiente; si sigue en otro renglón, el número se repite entre paréntesis. La cuerda y el dedo salen para esa posición. Es solo una guía: el micro puntúa la nota, no cómo se toca. En «⚙️ Ajustes», «Posición de la mano» lo quita, y entonces los dedos salen como si todo fuera en primera.

Al importar un MusicXML que trae números de dedo (o textos como «3ª pos.»), la posición se deduce de ellos: hasta el siguiente número, la mano se queda donde está. Sin números no se puede saber, porque la misma nota se toca en varias posiciones; solo es seguro que lo más agudo que Si5 pide salir de primera o estirar el cuarto dedo. `fotos_a_musicxml.py` lee los números y los colores de rotulador (más abajo); las obras que vienen con la app no los llevan.

En el editor, en «Posición», se toca la primera nota del grupo y la última (pueden estar a mitad de compás) y se elige de I a VII (en la app salen en números romanos, y los dedos en cifras). «✨ Proponer en las notas agudas» pone una posición a las que no caben en primera, para revisarla. Lo que no tiene ninguna sale en primera. No hay media posición.

En la partitura, el número de dedo sale encima de cada nota solo en las posiciones que se elijan en «⚙️ Ajustes» («Dedos en la partitura»; al principio, V, VI y VII). Puede salir en todas las notas de esas posiciones o «Solo al cambiar», en la primera de cada una. Vale también para el PDF, que con «En todas las notas» lleva además todos los números que traía el MusicXML. En «Las cuerdas» el dedo sale siempre.

### Estudiar unos compases

Con «Desde el compás» y «Hasta el compás», o tocándolos en la partitura con «👆 Elegir en la partitura», se estudia solo ese trozo en «Empezar», «Concierto» y «Escuchar». «🔁 Repetir» lo repite sin parar en «Empezar» y «Escuchar»; al pulsar «Parar» sale el resumen de la última vuelta entera. Cada pieza recuerda sus compases. En «Empezar» también se va a otro compás con «◀ Compás» y «Compás ▶», o tocándolo en la partitura. Una nota ligada desde antes del trozo no se pide.

Los compases se numeran como en los libros: la anacrusa no cuenta, y un compás partido por una repetición cuenta una sola vez (`bookNumbers`). Si el MusicXML trae otra numeración, se respeta. «𝄇 Hacer las repeticiones» toca la pieza entera como está escrita, cada vez con su casilla; viene marcada en las piezas que tienen casillas. Sin marcar, todo se toca una vez, con la última casilla (`playOrder`). Con un trozo elegido, o con la grabación del acompañamiento, no se repite. Mientras se toca, la partitura sale con los compases escritos uno detrás de otro, en el orden en que suenan.

En «Concierto» no hace falta salir: en «⏸ Pausa», con «👆 Estudiar un pasaje» o tocando un compás en la partitura, se ve la pieza entera con los fallos marcados. Se señala desde qué compás y hasta cuál, y el pasaje se repite, con su cuenta de entrada, hasta que se pulse «Parar», «Otro pasaje» o «↩ Volver al concierto», que sigue por donde se dejó y con lo ya puntuado. Con «Hasta el final» se toca una vez desde ese compás. La velocidad que se ponga estudiando no cambia la del concierto, y nunca baja sola. Al acabar un concierto también se puede ir a estudiar un pasaje desde el resultado: al tocar una nota, el pasaje empieza en su compás y solo queda señalar hasta dónde; de ahí se vuelve al principio.

### El arco al empezar

En «Empezar» y «Concierto», la primera nota dice cómo va el arco, con el signo de las partituras: «Arco abajo» (⊓) o «Arco arriba» (V). Vale para el principio de la pieza, para el primer compás elegido, para cada vuelta de un pasaje y para el compás al que se va con «◀ Compás» y «Compás ▶». El micro no lo comprueba.

Solo se da por seguro si está escrito en esa nota: lo trae el MusicXML (`<down-bow/>`, `<up-bow/>`), se ha puesto en el editor o se ha elegido en «El arco en la primera nota». Si no, sale con el borde a rayas y «(creo)», y se supone así (`readBows`): si la partitura trae ligaduras y algún arco escrito antes, se cuentan las arcadas desde ahí; si no, el primer tiempo del compás va hacia abajo y lo de antes se alterna hasta llegar a él, así que una anacrusa de una nota va hacia arriba. Las obras que vienen con la app no llevan arcos ni ligaduras, y `fotos_a_musicxml.py` lee las ligaduras y los signos de arco que van encima de las notas. Un signo escrito en una notita de adorno vale para su nota.

En una partitura propia, lo elegido se guarda en la nota (campo `v` de `score`); en las que vienen con la app, aparte (localStorage `violin.bows`).

### La pausa

«⏸ Pausa» para en cualquier momento de «Empezar», «Concierto» y «Escuchar», y «▶ Seguir» continúa desde ahí, sin perder lo ya tocado. En «Concierto» la música retrocede hasta cuatro tiempos y cuenta otra vez hasta el sitio donde se paró, para dar tiempo a colocar el violín; las notas que ya tenían resultado lo conservan. En pausa también se pueden cambiar la velocidad y el metrónomo. Si se apaga la pantalla o se va a otra app, se queda en pausa. En «Empezar», el rato en pausa no cuenta como tiempo buscando la nota.

### La cuenta atrás

En «Empezar» no hay ritmo, y el arco solo se indica en la primera nota: cuando la nota está afinada se pone verde, cuenta 2, 1 (un segundo cada número) mientras se mantiene y pasa a la siguiente. En «Mantener cada nota» se elige de 1 a 5 segundos. Un corte de hasta 1,5 s, como un cambio de arco, deja la cuenta parada; si se desafina más de 0,3 s, empieza otra vez. Dos notas iguales seguidas no piden cambio de arco: la cuenta se repite. Las notitas de adorno siguen siendo cortas. El tiempo del resumen es lo que se tarda en encontrar la nota, sin la cuenta.

### De oído

Con «De oído», en «Empezar» la aguja, los colores y los hercios están escondidos mientras se busca la nota. Cuando la nota lleva 0,8 s quieta, esté afinada o no, sale la aguja. Si está afinada (según la exigencia elegida), empieza la cuenta atrás con la aguja a la vista; si no, la app dice hacia dónde mover el dedo y vuelve a esconder la aguja en cuanto se mueve o se vuelve a tocar. El resumen cuenta las notas afinadas a la primera, y la tendencia sale solo de esa primera comprobación. Las notitas de adorno van como siempre, porque son demasiado cortas para buscarlas.

### Cuerda al aire y bordón

Con «Cuerda al aire (pizzicato)», en «Empezar» la app pellizca la cuerda que se llama como la nota que toca (Sol, Re, La o Mi, en cualquier octava) para compararla de oído. Mientras suena, alrededor de un segundo, el micro no cuenta, y ese tiempo no suma en el resumen. No suena en las notas repetidas, ni en las notitas de adorno ni justo después de una. En «Concierto» no se usa: el micro confundiría el pizzicato con el violín. El «Bordón» es otra cosa: una nota grave que suena todo el rato.

### Los colores

La nota que toca cambia de color y de signo mientras suena: verde ✓ afinada, roja ↑ baja, azul ↓ alta y gris ✕ otra nota. Los mismos colores salen en el medidor y en el resultado del concierto.

### Concierto

En «🎸 Concierto» las notas bajan solas al ritmo de la partitura, tras una cuenta de entrada de un compás (dos si tiene menos de tres tiempos, y lo que falte si la pieza empieza en anacrusa), a la velocidad elegida. Nada se para si una nota falla. Cada una vale si suena desde un poco antes hasta 0,3 s después de su sitio, y se puntúa la afinación mediana según la exigencia elegida. Al final (o al pulsar «Parar») salen las estrellas, el resultado de cada nota y tres cosas que repasar. Las notitas de adorno se ven pero no cuentan, y en dos notas iguales seguidas no se comprueba el cambio de arco.

La velocidad y el metrónomo se eligen en la propia pantalla del concierto y se cambian en marcha, sin parar la pieza; «↺» vuelve al principio. La velocidad va en pulsaciones por minuto («Negra a 60»; en 6/8, negra con puntillo; en 2/2, blanca), o en tanto por ciento si la partitura no guardó los compases. Cada pieza recuerda la suya. Si la partitura cambia de velocidad, el número es el del primer compás elegido y lo demás cambia en proporción. Si no dice ninguna, como las que salen de `fotos_a_musicxml.py`, la app le pone 90 negras por minuto y lo avisa. «Escuchar» va siempre a la velocidad de la partitura, que se cambia en el editor.

El «Metrónomo» marca los tiempos del compás, con el primero más fuerte, y si se quiere también sus partes (corcheas, tresillos o semicorcheas), más flojas. En 6/8, 9/8 y 12/8 cada tiempo son tres corcheas. En el concierto, los silencios largos se acortan en compases enteros, para no romper el pulso. Con una grabación, los golpes la siguen, así que son tan regulares como ella. Mientras está puesto, se ve dónde cae cada pulso: en la partitura, la nota sale sobre una banda violeta (más oscura en el primer tiempo) o, si el pulso cae a mitad de una nota o en un silencio, hay una raya de puntos; en las cuerdas, una raya blanca cruza la pantalla y la nota lleva la base blanca. El golpe es ruido y no una nota, para que el micro no lo confunda con el violín. Las partituras que no guardaron los compases hay que añadirlas otra vez para usarlo.

### Seguir a la grabación del acompañamiento

Con «🎹 Añadir la grabación del acompañamiento», «Escuchar» y «Concierto» usan una grabación de verdad y las notas siguen su pulso, también cuando frena o acelera. La partitura tiene que traer las notas del acompañamiento además de las del violín (por ejemplo, el libro de piano, que lleva las dos): con las del violín solas no se sigue bien, y la app lo avisa. `www/sincro.js` compara en el móvil, en un Worker, las notas y los ataques de la grabación con la partitura, en trocitos de media negra. La grabación se guarda en el móvil (IndexedDB), una por pieza, y se quita con la pieza. Si no se parece lo bastante a la partitura, se rechaza. Las repeticiones y los saltos tienen que venir escritos seguidos.

Medido con una grabación de piano de 95 compases y su partitura leída con homr: todos los compases salvo uno caen a menos de 0,1 s de una alineación de referencia hecha aparte, y ese a menos de 0,2 s. Con audio sintético de tiempos conocidos, el error máximo fue de 0,03 s.

### De fotos o PDF a MusicXML

`herramientas/fotos_a_musicxml.py` lee fotos y PDF en el ordenador, sin subirlos a ningún sitio. Necesita [uv](https://docs.astral.sh/uv/), que instala lo demás. Una subcarpeta por pieza, con las páginas en orden de nombre:

```
uv run fotos_a_musicxml.py "Mis partituras"
uv run fotos_a_musicxml.py "Libro.pdf" --paginas 4-6 --nombre "Mi pieza"
```

Un PDF suelto dentro de la carpeta cuenta como una pieza.

Al lado de cada pieza deja el `.musicxml` y un `… - revisar.html` con la foto junto a lo leído. Las notas pequeñas del piano se marcan como notas guía (`<cue/>`), se ven en azul en el informe y Afina las quita. Para reconocerlas compara su tamaño y mira si el violín está en silencio. Una pieza ya hecha se vuelve a leer con `--repetir`. Una nota mal leída que dure lo mismo no sale marcada: hay que compararlo siempre.

También lee los números de dedo que van encima de las notas, y de ellos saca Afina la posición. Los que van debajo del pentagrama no se usan, porque suelen ser otra digitación. La excepción son los trozos con «sul G» y raya discontinua: ahí sí se leen, y se entiende que todo va en esa cuerda. Los números que tocan otro signo a veces se pierden.

Muchas partituras solo ponen el «3» en los primeros tresillos. Si a un compás de 4/4, 3/4, 2/4 o 2/2 le sobra tiempo, cada grupo de tres corcheas unidas pasa a ser un tresillo, siempre que así cuadre mejor (`poner_tresillos`). El programa dice en cuántos compases lo ha hecho.

Los signos de arco impresos encima de las notas (la V y la puerta) se leen comparando su forma (`buscar_arcos`) y salen como `<up-bow/>` y `<down-bow/>`. Comprobado a ojo en nueve páginas de dos libros escaneados: de 104 signos, 103 en su nota, uno sin poner y ninguno al revés. En dos de esas páginas, que no se usaron para ajustarlo, 25 de 26. Los escritos a mano no se han probado, y los que van debajo del pentagrama no se leen.

Para marcar la posición a mano, se pinta con rotulador (la nota, o una raya por encima), se escanea **en color** y se dice qué es cada color:

```
uv run fotos_a_musicxml.py "Mis partituras" --colores "amarillo=3 azul=4"
```

O se deja en un `colores.json` dentro de la carpeta, y vale siempre: `{"amarillo": 3, "azul": 4}`. Colores: amarillo, naranja, rojo, rosa, morado, azul y verde. Sirven también los tonos suaves; el rosa y el morado claros se parecen mucho, así que conviene comprobarlos. Una nota suelta con color solo por encima se toma por una mancha. Lo que no está pintado es primera, salvo que un número de dedo diga otra cosa; donde hay color, manda el color. En el MusicXML queda escrito «3ª pos.» donde cambia, y se puede corregir en MuseScore. Las piezas ya hechas necesitan `--repetir`, que borra las correcciones.

Las fotos y partituras de cada usuario no se suben al repo.

## Obras que vienen con la app

`piezas/` guarda en MusicXML las obras transcritas de ediciones en dominio público. La app las lee de `www/piezas.js`, que se rehace con `node herramientas/piezas_a_js.js` (necesita Playwright con Chromium) después de cambiar una partitura o el lector de la app (`parseScore`, `PIECE_FORMAT`).

| Obra | Edición de la que sale |
| --- | --- |
| Martini, Gavota | F. Hermann, Edition Peters 7931, hacia 1891 |
| Bach, Bourrée I y II, BWV 1009 | Bach-Gesellschaft, en la versión de [Mutopia](https://www.mutopiaproject.org) (dominio público), transportada de do a sol |
| Seitz, Concierto n.º 2, op. 13, 3.er mov. | Carl Fischer, 1904 |
| Seitz, Concierto n.º 5, op. 22, 1.er y 3.er mov. | Carl Fischer |
| Vivaldi, Concierto en la menor, op. 3 n.º 6, tres movimientos | T. Nachéz, Schott, 1912 ([IMSLP 161897](https://imslp.org/wiki/Special:ImagefromIndex/161897)) |
| Vivaldi, Concierto en sol menor, op. 12 n.º 1, tres movimientos | T. Nachéz, Schott, 1912 ([IMSLP 794942](https://imslp.org/wiki/Special:ImagefromIndex/794942)) |
| Händel, Sonata en fa mayor, HWV 370, cuatro movimientos | F. A. Gevaert ([IMSLP 11695](https://imslp.org/wiki/Special:ImagefromIndex/11695)) |
| Händel, Sonata en re mayor, HWV 371, cuatro movimientos | F. A. Gevaert ([IMSLP 11693](https://imslp.org/wiki/Special:ImagefromIndex/11693)) |
| Fiocco, Allegro | A. Bent y N. O’Neill, Schott, 1910 ([IMSLP 31670](https://imslp.org/wiki/Special:ImagefromIndex/31670)) |
| Dittersdorf, Danza alemana | W. Burmester, Schlesinger, 1906 ([IMSLP 665826](https://imslp.org/wiki/Special:ImagefromIndex/665826)) |
| Bach, Concierto para dos violines, BWV 1043, 1.er mov., los dos violines | A. Moser, Edition Peters ([IMSLP 457260](https://imslp.org/wiki/Special:ImagefromIndex/457260) y [457261](https://imslp.org/wiki/Special:ImagefromIndex/457261)) |

Solo llevan notas y ritmo: sin arcos, ligaduras de expresión, matices, trinos ni digitación de la edición. Los compases en los que solo toca la orquesta son silencios, y se han quitado las introducciones y los finales sin violín. La numeración de compases cuenta esas introducciones. En el concierto para dos violines cada violín es una pieza, con el otro de fondo. En la Gavota falta el adorno del compás 17. En la Bourrée no se hace el da capo. En las sonatas de Händel se han dejado fuera las versiones adornadas («ossia», «Double»), las cadencias y las notitas con que acaban los trinos. Las ediciones no dan metrónomo: la velocidad (`<sound tempo>`) la hemos puesto nosotros.

Solo se añaden obras de dominio público, y siempre desde una edición que también lo sea.

## Quitar el violín de una grabación

`herramientas/quitar_violin.py` separa el violín de una grabación en el ordenador, sin subirla a ningún sitio, y deja el acompañamiento listo para cargarlo en «Acompañamiento»:

```
uv run quitar_violin.py "Mi grabación.mp3"
uv run quitar_violin.py "Carpeta con grabaciones"
```

Guarda al lado `… - acompañamiento.mp3` y `… - violín.mp3`. Usa [BS-RoFormer Strings](https://huggingface.co/Jotapemj/bs-roformer-strings) (MIT), que quita toda la cuerda frotada: sirve con piano, guitarra u órgano, pero con orquesta también se lleva sus violines, violas y chelos. El pizzicato puede quedarse.

Sin tarjeta gráfica cada minuto de música tarda unos 10 minutos o más. Con una NVIDIA, `uv run --no-sources quitar_violin.py …` la aprovecha. `--wav` guarda sin pérdida y `--repetir` rehace lo ya hecho.
