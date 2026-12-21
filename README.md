# Afina

Entrenador de afinación para violín (Android). La app es una web (`www/index.html`, sin librerías) empaquetada con Capacitor.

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
