package org.reelstudio.editor;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.AtomicFile;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.HashSet;
import java.util.Set;

final class LocalMedia {
    private static final long FILE_LIMIT = 1024L * 1024 * 1024;
    private static final long RESERVE = 128L * 1024 * 1024;
    final File sources;
    private final ContentResolver resolver;
    private final AtomicFile draft;

    LocalMedia(Context context) {
        File root = context.getNoBackupFilesDir();
        sources = new File(root, "sources");
        draft = new AtomicFile(new File(root, "timeline.bin"));
        resolver = context.getContentResolver();
    }

    Timeline load() throws IOException {
        if (!draft.getBaseFile().exists() && !new File(draft.getBaseFile() + ".bak").exists()) {
            return new Timeline();
        }
        try (FileInputStream input = draft.openRead()) {
            return Timeline.read(input);
        }
    }

    void save(Timeline timeline) throws IOException {
        FileOutputStream output = draft.startWrite();
        try {
            timeline.write(output);
            draft.finishWrite(output);
        } catch (Exception failure) {
            draft.failWrite(output);
            throw failure;
        }
    }

    // Undo snapshots share sources. Only collect unused imports after a fresh load.
    void clean(Timeline timeline) {
        Set<String> used = new HashSet<>();
        for (Timeline.Cut clip : timeline.clips) used.add(clip.file);
        if (timeline.audio != null) used.add(timeline.audio.file);
        File[] files = sources.listFiles();
        if (files == null) return;
        for (File file : files) {
            if (file.getName().startsWith("media-") && !used.contains(file.getName())) {
                file.delete();
            }
        }
    }

    private String displayName(Uri uri, boolean video) {
        String column = OpenableColumns.DISPLAY_NAME;
        try (Cursor cursor = resolver.query(uri, new String[]{column}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                String name = cursor.getString(0);
                if (name != null && !name.isEmpty()) {
                    return name.substring(0, Math.min(120, name.length()))
                            .replaceAll("[\\p{Cc}\\p{Cf}]", "");
                }
            }
        } catch (RuntimeException ignored) {
            // Some document providers only support openInputStream.
        }
        return video ? "Видео" : "Звук";
    }

    Timeline.Cut copyIn(Uri uri, boolean video, File directory) throws IOException {
        if (uri == null || !"content".equals(uri.getScheme()) || uri.getAuthority() == null) {
            throw new IOException("Нужен файл из системного меню");
        }
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Нет хранилища");
        long budget = Math.min(FILE_LIMIT, directory.getUsableSpace() - RESERVE);
        File file = File.createTempFile("media-", ".bin", directory);
        try {
            try (InputStream input = resolver.openInputStream(uri);
                 OutputStream output = new FileOutputStream(file)) {
                if (input == null) throw new IOException("Файл недоступен");
                transfer(input, output, budget);
            }
            long duration;
            try (MediaMetadataRetriever probe = new MediaMetadataRetriever()) {
                probe.setDataSource(file.getAbsolutePath());
                int key = video ? MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO
                        : MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO;
                if (!"yes".equals(probe.extractMetadata(key))) {
                    throw new IOException(video ? "Нет видео" : "Нет звуковой дорожки");
                }
                duration = Long.parseLong(probe.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION));
            }
            return new Timeline.Cut(file.getName(), displayName(uri, video), duration, 0,
                    duration, video ? 100 : 30, "", Timeline.Look.NATURAL, false);
        } catch (Exception failure) {
            file.delete();
            throw failure;
        }
    }

    static void transfer(InputStream input, OutputStream output, long remaining) throws IOException {
        byte[] buffer = new byte[128 * 1024];
        int size;
        while ((size = input.read(buffer)) != -1) {
            if (Thread.currentThread().isInterrupted()) throw new IOException("Прервано");
            if (size > remaining) throw new IOException("Мало места или файл больше 1 ГиБ");
            output.write(buffer, 0, size);
            remaining -= size;
        }
    }

    String publish(File movie) throws IOException {
        String name = "Reel-" + System.currentTimeMillis() + ".mp4";
        ContentValues meta = new ContentValues();
        meta.put(MediaStore.Video.Media.DISPLAY_NAME, name);
        meta.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
        meta.put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/Reel Studio");
        meta.put(MediaStore.Video.Media.IS_PENDING, 1);
        Uri uri = resolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, meta);
        if (uri == null) throw new IOException("Галерея недоступна");
        try {
            try (InputStream input = new FileInputStream(movie);
                 OutputStream output = resolver.openOutputStream(uri, "w")) {
                if (output == null) throw new IOException("Не удалось записать MP4");
                transfer(input, output, Long.MAX_VALUE);
            }
            meta.clear();
            meta.put(MediaStore.Video.Media.IS_PENDING, 0);
            if (resolver.update(uri, meta, null, null) != 1) throw new IOException("Ошибка галереи");
            return name;
        } catch (Exception failure) {
            resolver.delete(uri, null, null);
            throw failure;
        }
    }
}
