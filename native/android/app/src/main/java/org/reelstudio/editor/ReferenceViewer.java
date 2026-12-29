package org.reelstudio.editor;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.widget.MediaController;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.VideoView;

import java.io.File;
import java.io.IOException;
import java.text.DateFormat;

final class ReferenceViewer {
    private final Activity host;
    private final ReferenceShelf shelf;

    ReferenceViewer(Activity host) {
        this.host = host;
        shelf = new ReferenceShelf(host.getNoBackupFilesDir());
    }

    void show() {
        File[] items = shelf.entries();
        String[] labels = new String[items.length];
        DateFormat date = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT);
        for (int i = 0; i < items.length; i++) {
            File item = items[i];
            String hint = date.format(item.lastModified());
            if (item.getName().endsWith(".txt")) {
                try {
                    String note = shelf.read(item).replace('\n', ' ');
                    hint = note.substring(0, Math.min(42, note.length()));
                } catch (IOException | IllegalArgumentException badNote) {
                    hint = "Повреждённая заметка";
                }
            } else {
                hint = "Видео  •  " + hint;
            }
            labels[i] = hint;
        }
        AlertDialog.Builder list = new AlertDialog.Builder(host).setTitle("Референсы")
                .setNegativeButton("Закрыть", null);
        if (items.length == 0) {
            list.setMessage("В другом приложении выберите «Поделиться» → Reel Studio. Можно сохранить видео, ссылку или текст.");
        } else {
            list.setItems(labels, (dialog, index) -> open(items[index]));
        }
        list.show();
    }

    private void open(File item) {
        AlertDialog.Builder dialog = new AlertDialog.Builder(host)
                .setPositiveButton("Назад", (d, w) -> show())
                .setNegativeButton("Удалить", (d, w) -> confirmRemoval(item));
        if (item.getName().endsWith(".bin")) {
            VideoView movie = new VideoView(host);
            movie.setMediaController(new MediaController(host));
            dialog.setView(movie).setOnDismissListener(d -> movie.stopPlayback()).show();
            movie.setVideoPath(item.getAbsolutePath());
            movie.start();
        } else {
            try {
                String note = shelf.read(item);
                TextView text = new TextView(host);
                text.setText(note);
                text.setTextSize(17);
                text.setTextIsSelectable(true);
                text.setPadding(40, 40, 40, 40);
                ScrollView scroll = new ScrollView(host);
                scroll.addView(text);
                dialog.setView(scroll).setNeutralButton("Копировать", (d, w) ->
                        host.getSystemService(ClipboardManager.class)
                                .setPrimaryClip(ClipData.newPlainText("Референс", note)));
            } catch (IOException | IllegalArgumentException badNote) {
                dialog.setMessage("Не удалось открыть заметку");
            }
            dialog.show();
        }
    }

    private void confirmRemoval(File item) {
        new AlertDialog.Builder(host).setMessage("Удалить этот референс из Reel Studio?")
                .setNegativeButton("Отмена", (dialog, which) -> show())
                .setPositiveButton("Удалить", (dialog, which) -> {
                    if (!item.delete()) Toast.makeText(host, "Ошибка удаления", Toast.LENGTH_SHORT).show();
                    show();
                }).show();
    }
}
