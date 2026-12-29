package org.reelstudio.editor;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Process;
import android.view.Gravity;
import android.widget.TextView;

import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A single incoming item always requires a confirmation before any content is opened. */
public final class ShareActivity extends Activity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private ReferenceShelf shelf;
    private TextView status;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        shelf = new ReferenceShelf(getNoBackupFilesDir());
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setTextSize(17);
        status.setPadding(40, 40, 40, 40);
        setContentView(status);
        Intent share = getIntent();
        if (!Intent.ACTION_SEND.equals(share.getAction())) {
            finish();
            return;
        }
        try {
            String type = share.getType();
            if ("text/plain".equals(type)) {
                String note = ReferenceShelf.note(share.getCharSequenceExtra(Intent.EXTRA_TEXT));
                confirm(note, () -> shelf.addText(note));
            } else if (type != null && type.startsWith("video/")) {
                Uri uri = share.getParcelableExtra(Intent.EXTRA_STREAM);
                if (uri == null || !"content".equals(uri.getScheme()) || uri.getAuthority() == null
                        || checkUriPermission(uri, Process.myPid(), Process.myUid(),
                        Intent.FLAG_GRANT_READ_URI_PERMISSION) != PackageManager.PERMISSION_GRANTED) {
                    result("Приложение не дало доступ к видео");
                    return;
                }
                confirm("Скопировать одно видео в закрытую папку Reel Studio? До 1 ГиБ.",
                        () -> importVideo(uri));
            } else {
                result("Отправьте одно видео, текст или ссылку");
            }
        } catch (RuntimeException invalid) {
            result("Не удалось прочитать данные. Пришлите одно видео или до 4000 символов");
        }
    }

    private interface Save { void run() throws Exception; }

    private void confirm(String message, Save save) {
        new AlertDialog.Builder(this).setTitle("Сохранить как референс?").setMessage(message)
                .setNegativeButton("Отмена", (dialog, which) -> finish())
                .setOnCancelListener(dialog -> finish())
                .setPositiveButton("Сохранить", (dialog, which) -> {
                    status.setText("Сохраняем на устройстве…");
                    worker.execute(() -> {
                        try {
                            save.run();
                            runOnUiThread(() -> result("Сохранено. Откройте «Референсы» в Reel Studio"));
                        } catch (Exception failure) {
                            runOnUiThread(() -> result(shelf.entries().length >= ReferenceShelf.MAX_NOTES
                                    ? "Сохранено 24 референса. Удалите один в Reel Studio"
                                    : "Не удалось сохранить. Проверьте формат, размер и доступ к файлу"));
                        }
                    });
                }).show();
    }

    private void importVideo(Uri uri) throws Exception {
        shelf.prepare();
        LocalMedia media = new LocalMedia(this);
        Timeline.Cut video = media.copyIn(uri, true, getCacheDir());
        File copy = new File(getCacheDir(), video.file);
        try {
            if (!Thread.currentThread().isInterrupted()) shelf.addVideo(copy);
        } finally {
            copy.delete();
        }
    }

    private void result(String text) {
        if (isDestroyed() || isFinishing()) return;
        new AlertDialog.Builder(this).setMessage(text)
                .setPositiveButton("Закрыть", (dialog, which) -> finish())
                .setOnCancelListener(dialog -> finish()).show();
    }

    @Override protected void onDestroy() {
        worker.shutdownNow();
        super.onDestroy();
    }
}
