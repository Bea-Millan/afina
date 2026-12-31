package es.beamillan.afina;

import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import androidx.core.content.FileProvider;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Saca un archivo de texto de la app con el menú «Compartir» de Android (la web, sola, no puede descargar aquí). */
@CapacitorPlugin(name = "Compartir")
public class CompartirPlugin extends Plugin {

    @PluginMethod
    public void archivo(PluginCall call) {
        String name = call.getString("name"), data = call.getString("data");
        if (name == null || data == null) {
            call.reject("Faltan datos");
            return;
        }
        try {
            File dir = new File(getContext().getCacheDir(), "compartir");
            if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("No se puede crear la carpeta");
            File file = new File(dir, new File(name).getName());
            try (FileOutputStream out = new FileOutputStream(file)) {
                out.write(data.getBytes(StandardCharsets.UTF_8));
            }
            Uri uri = FileProvider.getUriForFile(getContext(), getContext().getPackageName() + ".fileprovider", file);
            Intent send = new Intent(Intent.ACTION_SEND)
                .setType("application/json")
                .putExtra(Intent.EXTRA_STREAM, uri)
                .putExtra(Intent.EXTRA_SUBJECT, file.getName())
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            send.setClipData(ClipData.newRawUri(file.getName(), uri));
            getActivity().startActivity(Intent.createChooser(send, null));
            call.resolve();
        } catch (IOException | RuntimeException e) {
            call.reject("No se ha podido compartir", e);
        }
    }
}
