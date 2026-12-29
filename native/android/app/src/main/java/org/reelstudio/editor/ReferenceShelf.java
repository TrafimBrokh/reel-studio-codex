package org.reelstudio.editor;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.Comparator;
import java.util.UUID;

/** Private reference files are separate from draft sources and never enter an export. */
final class ReferenceShelf {
    static final int MAX_NOTES = 24;
    private static final int MAX_TEXT = 4000;
    private final File folder;

    ReferenceShelf(File privateRoot) {
        folder = new File(privateRoot, "references");
    }

    static String note(CharSequence value) {
        if (value == null || value.length() > MAX_TEXT) {
            throw new IllegalArgumentException("Для заметки нужно от 1 до 4000 символов");
        }
        String text = value.toString().trim();
        if (text.isEmpty() || text.indexOf(0) >= 0) {
            throw new IllegalArgumentException("Нет текста для сохранения");
        }
        return text;
    }

    File[] entries() {
        File[] items = folder.listFiles(file -> file.isFile()
                && file.getName().matches("ref-[a-f0-9-]+[.](txt|bin)"));
        if (items == null) return new File[0];
        Arrays.sort(items, Comparator.comparingLong(File::lastModified).reversed());
        return items;
    }

    String read(File file) throws IOException {
        if (file.length() > MAX_TEXT * 4L) throw new IOException("Слишком длинная заметка");
        return note(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8));
    }

    void addText(String text) throws IOException {
        byte[] bytes = note(text).getBytes(StandardCharsets.UTF_8);
        prepare();
        File part = File.createTempFile("note-", ".part", folder);
        try {
            Files.write(part.toPath(), bytes);
            store(part, ".txt");
        } finally {
            part.delete();
        }
    }

    void prepare() throws IOException {
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("Нет хранилища");
        if (entries().length >= MAX_NOTES) throw new IOException("Удалите лишний референс");
    }

    void addVideo(File verifiedCopy) throws IOException {
        store(verifiedCopy, ".bin");
    }

    private void store(File part, String suffix) throws IOException {
        synchronized (ReferenceShelf.class) {
            prepare();
            File target = new File(folder, "ref-" + UUID.randomUUID() + suffix);
            Files.move(part.toPath(), target.toPath());
        }
    }
}
