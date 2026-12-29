package org.reelstudio.editor;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;

public final class TimelineTest {
    private static void rejects(Runnable edit) {
        try {
            edit.run();
            throw new AssertionError("Invalid change accepted");
        } catch (IllegalArgumentException expected) {}
    }

    public static void main(String[] args) throws Exception {
        Timeline.Cut a = new Timeline.Cut("media-1.bin", "пример 1.mp4", 7000,
                1000, 4000, 80, "Привет", Timeline.Look.MONO, true);
        Timeline.Cut b = new Timeline.Cut("media-2.bin", "two.mp4", 4000,
                500, 3000, 100, "", Timeline.Look.NATURAL, false);
        Timeline base = new Timeline();
        base.add(a);
        base.add(b);
        Timeline edited = new Timeline(base);
        edited.frame = Timeline.Frame.SQUARE;
        edited.move(0, 1);
        assert edited.start(1) == 2500;
        assert base.clips.get(0) == a;
        edited.split(1, 3590);
        assert edited.length() == 5500 && base.length() == 5500;
        assert edited.clips.size() == 3 && base.clips.size() == 2;
        assert edited.clips.get(1).out == 2090;
        assert edited.clips.get(2).in == 2090;
        assert edited.clips.get(2).caption.equals("Привет");
        edited.audio = a.trim(500, 7000);
        assert edited.audioForExport().out == 6000;
        assert edited.audio.out == 7000;
        assert Timeline.milliseconds("11,025") == 11025;
        assert Timeline.seconds(2030).equals("2.03");
        rejects(() -> Timeline.milliseconds("-5"));
        rejects(() -> Timeline.milliseconds("NaN"));
        rejects(() -> a.trim(1000, 1002));
        rejects(() -> a.trim(100, 7001));
        rejects(() -> edited.split(2, 3000));
        rejects(() -> new Timeline.Cut("../x", "clip", 100, 0, 100, 30, "", a.look, false));
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        edited.write(bytes);
        Timeline copy = Timeline.read(new ByteArrayInputStream(bytes.toByteArray()));
        assert copy.audio.in == 500 && copy.audio.volume == 80;
        assert copy.length() == 5500 && copy.frame == Timeline.Frame.SQUARE;
        assert copy.clips.get(2).name.equals(a.name);
        assert copy.clips.get(2).look == a.look && copy.clips.get(2).fill;
        try {
            Timeline.read(new ByteArrayInputStream(bytes.toByteArray(), 0, bytes.size() - 3));
            throw new AssertionError("Truncated draft accepted");
        } catch (IOException expected) {}
        for (int i = 3; i < Timeline.MAX_CLIPS; i++) edited.add(a);
        rejects(() -> edited.add(a));
    }
}
