package org.reelstudio.editor;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** All time values are milliseconds. Immutable cuts can safely share a local source. */
final class Timeline {
    static final int MAX_CLIPS = 80;
    static final int MAX_CAPTION = 80;
    static final long MIN_MS = 100;
    static final long MAX_MS = 6 * 60 * 60 * 1000;
    private static final int FORMAT = 0x52530100;

    enum Frame {
        VERTICAL("9:16", 720, 1280), SQUARE("1:1", 720, 720), WIDE("16:9", 1280, 720);
        final String label;
        final int width, height;

        Frame(String label, int width, int height) {
            this.label = label;
            this.width = width;
            this.height = height;
        }

        @Override public String toString() { return label; }
    }

    enum Look {
        NATURAL("Оригинал"), MONO("Чёрно-белый"), RICH("Насыщенность"), SOFT("Размытие");
        final String label;
        Look(String label) { this.label = label; }
        @Override public String toString() { return label; }
    }

    static final class Cut {
        final String file, name, caption;
        final long duration, in, out;
        final int volume;
        final Look look;
        final boolean fill;

        Cut(String file, String name, long duration, long in, long out, int volume,
                String caption, Look look, boolean fill) {
            if (!file.matches("media-[a-zA-Z0-9-]+[.]bin") || name.length() > 160
                    || duration > MAX_MS || in < 0 || out > duration || out < MIN_MS
                    || in > out - MIN_MS || volume < 0 || volume > 100
                    || caption.length() > MAX_CAPTION) {
                throw new IllegalArgumentException("Проверьте длительность и границы клипа");
            }
            this.file = file;
            this.name = name;
            this.duration = duration;
            this.in = in;
            this.out = out;
            this.volume = volume;
            this.caption = caption;
            this.look = look;
            this.fill = fill;
        }

        Cut trim(long start, long end) {
            return new Cut(file, name, duration, start, end, volume, caption, look, fill);
        }

        long length() { return out - in; }

        void write(DataOutputStream outStream) throws IOException {
            outStream.writeUTF(file);
            outStream.writeUTF(name);
            outStream.writeLong(duration);
            outStream.writeLong(in);
            outStream.writeLong(out);
            outStream.writeInt(volume);
            outStream.writeUTF(caption);
            outStream.writeUTF(look.name());
            outStream.writeBoolean(fill);
        }

        static Cut read(DataInputStream stream) throws IOException {
            return new Cut(stream.readUTF(), stream.readUTF(), stream.readLong(), stream.readLong(),
                    stream.readLong(), stream.readInt(), stream.readUTF(), Look.valueOf(stream.readUTF()),
                    stream.readBoolean());
        }
    }

    final List<Cut> clips = new ArrayList<>();
    Frame frame = Frame.VERTICAL;
    Cut audio;

    Timeline() {}

    Timeline(Timeline other) {
        frame = other.frame;
        clips.addAll(other.clips);
        audio = other.audio;
    }

    void add(Cut cut) {
        if (clips.size() >= MAX_CLIPS) throw new IllegalArgumentException("До 80 фрагментов");
        clips.add(cut);
    }

    long start(int index) {
        long time = 0;
        for (int i = 0; i < index; i++) time += clips.get(i).length();
        return time;
    }

    long length() { return start(clips.size()); }

    void move(int index, int to) {
        Collections.swap(clips, index, to);
    }

    void split(int index, long playheadMs) {
        if (clips.size() >= MAX_CLIPS) throw new IllegalArgumentException("До 80 фрагментов");
        Cut old = clips.get(index);
        long boundary = old.in + playheadMs - start(index);
        if (boundary < old.in + MIN_MS || boundary > old.out - MIN_MS) {
            throw new IllegalArgumentException("Переместите курсор внутрь выбранного клипа");
        }
        clips.set(index, old.trim(old.in, boundary));
        clips.add(index + 1, old.trim(boundary, old.out));
    }

    Cut audioForExport() {
        if (audio == null || clips.isEmpty()) return null;
        return audio.trim(audio.in, Math.min(audio.out, audio.in + length()));
    }

    static long milliseconds(String seconds) {
        String value = seconds.trim().replace(',', '.');
        if (!value.matches("[0-9]{1,5}([.][0-9]{1,3})?")) {
            throw new IllegalArgumentException("Введите секунды с точностью до 0,001");
        }
        return new BigDecimal(value).movePointRight(3).longValueExact();
    }

    static String seconds(long ms) {
        return BigDecimal.valueOf(ms, 3).stripTrailingZeros().toPlainString();
    }

    void write(OutputStream stream) throws IOException {
        DataOutputStream out = new DataOutputStream(stream);
        out.writeInt(FORMAT);
        out.writeUTF(frame.name());
        out.writeInt(clips.size());
        for (Cut cut : clips) cut.write(out);
        out.writeBoolean(audio != null);
        if (audio != null) audio.write(out);
        out.flush();
    }

    static Timeline read(InputStream stream) throws IOException {
        DataInputStream in = new DataInputStream(stream);
        if (in.readInt() != FORMAT) throw new IOException("Неизвестный формат черновика");
        Timeline draft = new Timeline();
        draft.frame = Frame.valueOf(in.readUTF());
        int count = in.readInt();
        if (count < 0 || count > MAX_CLIPS) throw new IOException("Повреждён черновик");
        for (int i = 0; i < count; i++) draft.add(Cut.read(in));
        if (in.readBoolean()) draft.audio = Cut.read(in);
        return draft;
    }
}
