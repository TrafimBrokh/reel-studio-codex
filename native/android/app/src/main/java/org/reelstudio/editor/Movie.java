package org.reelstudio.editor;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.net.Uri;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;

import androidx.media3.common.Effect;
import androidx.media3.common.MediaItem;
import androidx.media3.common.audio.AudioProcessor;
import androidx.media3.common.audio.DefaultGainProvider;
import androidx.media3.common.audio.GainProcessor;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.effect.BitmapOverlay;
import androidx.media3.effect.GaussianBlur;
import androidx.media3.effect.HslAdjustment;
import androidx.media3.effect.OverlayEffect;
import androidx.media3.effect.Presentation;
import androidx.media3.effect.RgbFilter;
import androidx.media3.effect.StaticOverlaySettings;
import androidx.media3.transformer.Composition;
import androidx.media3.transformer.EditedMediaItem;
import androidx.media3.transformer.EditedMediaItemSequence;
import androidx.media3.transformer.Effects;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Both preview and export build fresh processors from the same timeline. */
@UnstableApi
final class Movie {
    static Composition create(File sources, Timeline timeline) {
        List<EditedMediaItem> cuts = new ArrayList<>();
        for (Timeline.Cut cut : timeline.clips) cuts.add(item(sources, cut, timeline.frame));
        List<EditedMediaItemSequence> sequences = new ArrayList<>();
        sequences.add(EditedMediaItemSequence.withAudioAndVideoFrom(cuts));
        Timeline.Cut audio = timeline.audioForExport();
        if (audio != null) {
            sequences.add(EditedMediaItemSequence.withAudioFrom(
                    Collections.singletonList(item(sources, audio, null))));
        }
        return new Composition.Builder(sequences)
                .setHdrMode(Composition.HDR_MODE_TONE_MAP_HDR_TO_SDR_USING_OPEN_GL).build();
    }

    private static EditedMediaItem item(File directory, Timeline.Cut cut, Timeline.Frame frame) {
        MediaItem.ClippingConfiguration.Builder range = new MediaItem.ClippingConfiguration.Builder()
                .setStartPositionMs(cut.in);
        if (cut.out < cut.duration) range.setEndPositionMs(cut.out);
        MediaItem media = new MediaItem.Builder().setUri(Uri.fromFile(new File(directory, cut.file)))
                .setClippingConfiguration(range.build()).build();

        List<AudioProcessor> audio = new ArrayList<>();
        if (cut.volume != 100) {
            audio.add(new GainProcessor(new DefaultGainProvider.Builder(cut.volume / 100f).build()));
        }
        List<Effect> video = new ArrayList<>();
        if (frame != null) {
            video.add(Presentation.createForWidthAndHeight(frame.width, frame.height,
                    cut.fill ? Presentation.LAYOUT_SCALE_TO_FIT_WITH_CROP : Presentation.LAYOUT_SCALE_TO_FIT));
            switch (cut.look) {
                case MONO: video.add(RgbFilter.createGrayscaleFilter()); break;
                case RICH: video.add(new HslAdjustment.Builder().adjustSaturation(30f).build()); break;
                case SOFT: video.add(new GaussianBlur(6f)); break;
                default: break;
            }
            if (!cut.caption.isEmpty()) video.add(title(cut.caption, frame.width));
        }
        // Media3 expects the original duration here, before applying the source range.
        return new EditedMediaItem.Builder(media).setDurationUs(cut.duration * 1000)
                .setRemoveVideo(frame == null).setEffects(new Effects(audio, video)).build();
    }

    private static OverlayEffect title(String text, int width) {
        int box = (int) (width * .86f);
        TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(Color.WHITE);
        paint.setTypeface(Typeface.DEFAULT_BOLD);
        StaticLayout layout;
        int size = 44;
        do {
            paint.setTextSize(size);
            layout = StaticLayout.Builder.obtain(text, 0, text.length(), paint, box)
                    .setAlignment(Layout.Alignment.ALIGN_CENTER).build();
            size -= 2;
        } while (layout.getLineCount() > 3 && size >= 22);
        Bitmap bitmap = Bitmap.createBitmap(box + 32, layout.getHeight() + 16, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint backing = new Paint(Paint.ANTI_ALIAS_FLAG);
        backing.setColor(0xB511121C);
        canvas.drawRoundRect(0, 0, bitmap.getWidth(), bitmap.getHeight(), 18, 18, backing);
        canvas.translate(16, 8);
        layout.draw(canvas);
        StaticOverlaySettings placement = new StaticOverlaySettings.Builder()
                .setBackgroundFrameAnchor(0, -.68f).setOverlayFrameAnchor(0, -1f).build();
        return new OverlayEffect(Collections.singletonList(
                BitmapOverlay.createStaticBitmapOverlay(bitmap, placement)));
    }
}
