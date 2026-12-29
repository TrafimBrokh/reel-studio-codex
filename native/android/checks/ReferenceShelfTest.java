package org.reelstudio.editor;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.Arrays;

public final class ReferenceShelfTest {
    private static void rejects(String text) {
        try {
            ReferenceShelf.note(text);
            throw new AssertionError("Invalid reference accepted");
        } catch (IllegalArgumentException expected) {}
    }

    public static void main(String[] args) throws Exception {
        ReferenceShelf shelf = new ReferenceShelf(new File(args[0]));
        rejects(null);
        rejects("   ");
        rejects("a\0b");
        rejects(new String(new char[4001]).replace('\0', 'x'));
        assert shelf.entries().length == 0;
        String link = "Ритм монтажа\nhttps://example.org/clip?t=5";
        shelf.addText("  " + link + "   ");
        assert shelf.read(shelf.entries()[0]).equals(link);
        File first = shelf.entries()[0];
        File cache = new File(args[0], "local copy.bin");
        byte[] arbitrary = {1, 2, 3};
        Files.write(cache.toPath(), arbitrary);
        shelf.addVideo(cache);
        assert !cache.exists() && shelf.entries().length == 2;
        for (File entry : shelf.entries()) {
            if (!entry.equals(first)) {
                assert entry.getName().endsWith(".bin");
                assert Arrays.equals(arbitrary, Files.readAllBytes(entry.toPath()));
            }
        }
        Files.createFile(first.getParentFile().toPath().resolve("note-123.part"));
        assert shelf.entries().length == 2;
        for (int i = 2; i < ReferenceShelf.MAX_NOTES; i++) shelf.addText("item " + i);
        try {
            shelf.addText("overflow");
            throw new AssertionError("Reference limit exceeded");
        } catch (IOException expected) {}
        assert first.delete();
        shelf.addText("replacement");
        assert shelf.entries().length == ReferenceShelf.MAX_NOTES;
    }
}
