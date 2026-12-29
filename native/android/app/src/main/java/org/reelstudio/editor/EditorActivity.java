package org.reelstudio.editor;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.util.ExperimentalApi;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.transformer.Composition;
import androidx.media3.transformer.CompositionPlayer;
import androidx.media3.transformer.ExportException;
import androidx.media3.transformer.ExportResult;
import androidx.media3.transformer.ProgressHolder;
import androidx.media3.transformer.Transformer;
import androidx.media3.ui.PlayerView;

import java.io.File;
import java.io.IOException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@UnstableApi
@ExperimentalApi
public final class EditorActivity extends Activity {
    private static final int VIDEO = 1, AUDIO = 2;
    private static final int MINT = 0xff86f7cd, PANEL = 0xff292b3d, INK = 0xff11121c;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ArrayDeque<Timeline> history = new ArrayDeque<>();
    private LocalMedia media;
    private Timeline timeline;
    private int selected;
    private PlayerView screen;
    private TextView status, empty;
    private LinearLayout track, actions;
    private HorizontalScrollView ribbon;
    private CompositionPlayer player;
    private Transformer encoder;
    private AlertDialog progress;
    private File temp;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        media = new LocalMedia(this);
        try {
            timeline = media.load();
            media.clean(timeline);
        } catch (Exception failure) {
            new AlertDialog.Builder(this).setTitle("Не удалось открыть черновик")
                    .setMessage("Сохранённые файлы оставлены на устройстве.")
                    .setPositiveButton("Закрыть", (dialog, which) -> finish())
                    .setCancelable(false).show();
            return;
        }
        build();
        refresh();
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private LinearLayout row() {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        return row;
    }

    private TextView label(String value, int size) {
        TextView text = new TextView(this);
        text.setText(value);
        text.setTextSize(size);
        text.setTextColor(0xffe6e8f7);
        text.setPadding(dp(6), dp(6), dp(6), dp(6));
        return text;
    }

    private Button button(LinearLayout parent, String text, boolean accent, Runnable run) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setSingleLine();
        button.setText(text);
        button.setTextSize(14);
        button.setTextColor(accent ? INK : Color.WHITE);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setMinimumWidth(dp(46));
        button.setMinWidth(dp(46));
        button.setPadding(dp(14), 0, dp(14), 0);
        GradientDrawable surface = new GradientDrawable();
        surface.setCornerRadius(dp(14));
        surface.setColor(accent ? MINT : PANEL);
        button.setBackground(surface);
        button.setOnClickListener(v -> run.run());
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, dp(48));
        params.setMargins(dp(3), dp(4), dp(3), dp(4));
        parent.addView(button, params);
        return button;
    }

    private HorizontalScrollView strip(LinearLayout root, LinearLayout contents) {
        HorizontalScrollView scroll = new HorizontalScrollView(this);
        scroll.addView(contents);
        root.addView(scroll, -1, -2);
        return scroll;
    }

    private void build() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(dp(8) + insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    dp(8) + insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout header = row();
        TextView name = label("Reel Studio", 20);
        name.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
        button(header, "+ Видео", false, () -> choose(VIDEO));
        button(header, "MP4", true, this::export);
        root.addView(header, -1, -2);

        screen = new PlayerView(this);
        screen.setBackgroundColor(Color.BLACK);
        screen.setControllerShowTimeoutMs(0);
        root.addView(screen, new LinearLayout.LayoutParams(-1, 0, 1));
        empty = label("Добавьте видео\n\nВыберите один или несколько файлов.\nЧерновик сохраняется на устройстве.", 17);
        empty.setGravity(Gravity.CENTER);
        empty.setOnClickListener(v -> choose(VIDEO));
        root.addView(empty, new LinearLayout.LayoutParams(-1, 0, 1));
        status = label("", 13);
        status.setSingleLine();
        status.setEllipsize(TextUtils.TruncateAt.END);
        root.addView(status);
        track = row();
        ribbon = strip(root, track);
        actions = row();
        strip(root, actions);
        setContentView(root);
    }

    private void refresh() {
        boolean hasCuts = !timeline.clips.isEmpty();
        selected = Math.max(0, Math.min(selected, timeline.clips.size() - 1));
        screen.setVisibility(hasCuts ? View.VISIBLE : View.GONE);
        ribbon.setVisibility(hasCuts ? View.VISIBLE : View.GONE);
        empty.setVisibility(hasCuts ? View.GONE : View.VISIBLE);
        actions.removeAllViews();
        track.removeAllViews();
        status.setText(timeline.frame + "   ·   " + Timeline.seconds(timeline.length()) + " с   ·   "
                + (hasCuts ? timeline.clips.get(selected).name : "Новый монтаж"));
        for (int i = 0; i < timeline.clips.size(); i++) {
            int index = i;
            Timeline.Cut cut = timeline.clips.get(i);
            String title = (i + 1) + "   " + Timeline.seconds(cut.length()) + " с"
                    + (cut.caption.isEmpty() ? "" : "   T");
            Button segment = button(track, title, i == selected, () -> {
                selected = index;
                refresh();
            });
            segment.setContentDescription(title + "  " + cut.name);
            if (i == selected) {
                ribbon.post(() -> ribbon.scrollTo(segment.getLeft() - dp(16), 0));
            }
        }
        if (hasCuts) {
            button(actions, "Правка", true, () -> editCut(false));
            button(actions, "Разрезать", false, this::split);
            if (selected > 0) button(actions, "←", false, () -> move(-1)).setContentDescription("Левее");
            if (selected + 1 < timeline.clips.size()) {
                button(actions, "→", false, () -> move(1)).setContentDescription("Правее");
            }
        }
        button(actions, timeline.audio == null ? "+ Звук" : "Звук", false, () -> {
            if (timeline.audio == null) choose(AUDIO); else editCut(true);
        });
        button(actions, timeline.frame.label, false, this::format);
        button(actions, "Референсы", false, () -> {
            if (player != null) player.pause();
            new ReferenceViewer(this).show();
        });
        if (!history.isEmpty()) button(actions, "Отменить", false, this::undo);
        if (hasCuts) button(actions, "Удалить клип", false, () -> {
            Timeline next = new Timeline(timeline);
            next.clips.remove(selected);
            commit(next, selected);
        });
        if (hasCuts || timeline.audio != null) {
            button(actions, "Новый монтаж", false, () ->
                    new AlertDialog.Builder(this).setMessage("Очистить текущий монтаж?")
                            .setPositiveButton("Очистить", (d, w) -> commit(new Timeline(), 0))
                            .setNegativeButton("Назад", null).show());
        }
        preview();
    }

    private void preview() {
        releasePreview();
        if (timeline.clips.isEmpty()) return;
        try {
            player = new CompositionPlayer.Builder(this).build();
            player.addListener(new Player.Listener() {
                @Override public void onPlayerError(PlaybackException error) {
                    notice("Ошибка просмотра • " + error.getErrorCodeName());
                }
            });
            screen.setPlayer(player);
            player.setComposition(Movie.create(media.sources, timeline), timeline.start(selected));
            player.prepare();
            screen.showController();
        } catch (RuntimeException failure) {
            releasePreview();
            notice("Невозможно открыть клип. Проверьте формат исходника");
        }
    }

    private void releasePreview() {
        if (player == null) return;
        screen.setPlayer(null);
        player.release();
        player = null;
    }

    private void notice(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    private boolean persist(Timeline next) {
        try {
            media.save(next);
            return true;
        } catch (IOException | RuntimeException failure) {
            notice("Не удалось сохранить черновик. Проверьте свободное место");
            return false;
        }
    }

    private void commit(Timeline next, int index) {
        if (!persist(next)) return;
        if (history.size() >= 20) history.removeFirst();
        history.addLast(timeline);
        timeline = next;
        selected = index;
        refresh();
    }

    private void undo() {
        if (!history.isEmpty() && persist(history.getLast())) {
            timeline = history.removeLast();
            refresh();
        }
    }

    private void move(int delta) {
        Timeline next = new Timeline(timeline);
        next.move(selected, selected + delta);
        commit(next, selected + delta);
    }

    private void split() {
        if (player == null) return;
        try {
            Timeline next = new Timeline(timeline);
            next.split(selected, player.getCurrentPosition());
            commit(next, selected + 1);
        } catch (IllegalArgumentException invalid) {
            notice(invalid.getMessage());
        }
    }

    private void format() {
        new AlertDialog.Builder(this).setTitle("Размер кадра")
                .setItems(new String[]{"9:16  •  720 × 1280", "1:1  •  720 × 720", "16:9  •  1280 × 720"},
                        (d, which) -> {
                            Timeline next = new Timeline(timeline);
                            next.frame = Timeline.Frame.values()[which];
                            commit(next, selected);
                        }).show();
    }

    private EditText time(LinearLayout form, String name, long value) {
        form.addView(label(name, 14));
        EditText field = new EditText(this);
        field.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        field.setText(Timeline.seconds(value));
        field.setSelectAllOnFocus(true);
        form.addView(field);
        return field;
    }

    private void editCut(boolean audio) {
        if (player != null) player.pause();
        Timeline.Cut old = audio ? timeline.audio : timeline.clips.get(selected);
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(20), 0, dp(20), dp(8));
        form.addView(label(old.name + "  ·  " + Timeline.seconds(old.duration) + " с", 14));
        if (audio) form.addView(label("Звук идёт от начала монтажа до конца выбранного отрезка или видео.", 14));
        EditText in = time(form, "Начало в исходнике, с", old.in);
        EditText out = time(form, "Конец в исходнике, с", old.out);
        TextView level = label("Громкость  " + old.volume + "%", 14);
        form.addView(level);
        SeekBar volume = new SeekBar(this);
        volume.setMax(100);
        volume.setProgress(old.volume);
        volume.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar bar, int value, boolean user) {
                level.setText("Громкость  " + value + "%");
            }
            @Override public void onStartTrackingTouch(SeekBar bar) {}
            @Override public void onStopTrackingTouch(SeekBar bar) {}
        });
        form.addView(volume, -1, dp(48));
        EditText title = new EditText(this);
        Spinner look = new Spinner(this);
        CheckBox crop = new CheckBox(this);
        if (!audio) {
            form.addView(label("Титр на весь фрагмент", 14));
            title.setHint("До 80 символов");
            title.setSingleLine();
            title.setFilters(new InputFilter[]{new InputFilter.LengthFilter(Timeline.MAX_CAPTION)});
            title.setText(old.caption);
            form.addView(title);
            form.addView(label("Эффект", 14));
            look.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                    Timeline.Look.values()));
            look.setSelection(old.look.ordinal());
            form.addView(look, -1, dp(48));
            crop.setText("Заполнить кадр с обрезкой");
            crop.setChecked(old.fill);
            form.addView(crop);
        }
        ScrollView scroll = new ScrollView(this);
        scroll.addView(form);
        AlertDialog.Builder builder = new AlertDialog.Builder(this)
                .setTitle(audio ? "Фоновый звук" : "Клип " + (selected + 1))
                .setView(scroll).setPositiveButton("Применить", null).setNegativeButton("Назад", null);
        if (audio) builder.setNeutralButton("Убрать", (d, w) -> {
            Timeline next = new Timeline(timeline);
            next.audio = null;
            commit(next, selected);
        });
        AlertDialog dialog = builder.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            try {
                Timeline.Cut cut = new Timeline.Cut(old.file, old.name, old.duration,
                        Timeline.milliseconds(in.getText().toString()),
                        Timeline.milliseconds(out.getText().toString()), volume.getProgress(),
                        title.getText().toString().trim(),
                        audio ? Timeline.Look.NATURAL : (Timeline.Look) look.getSelectedItem(),
                        crop.isChecked());
                Timeline next = new Timeline(timeline);
                if (audio) next.audio = cut; else next.clips.set(selected, cut);
                dialog.dismiss();
                commit(next, selected);
            } catch (IllegalArgumentException failure) {
                notice(failure.getMessage());
            }
        });
    }

    private void choose(int request) {
        if (player != null) player.pause();
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(request == VIDEO ? "video/*" : "audio/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, request == VIDEO);
        startActivityForResult(picker, request);
    }

    @Override protected void onActivityResult(int request, int resultCode, Intent data) {
        super.onActivityResult(request, resultCode, data);
        if (resultCode != RESULT_OK || data == null || (request != VIDEO && request != AUDIO)) return;
        List<Uri> uris = new ArrayList<>();
        ClipData chosen = data.getClipData();
        if (chosen != null) {
            for (int i = 0; i < chosen.getItemCount(); i++) uris.add(chosen.getItemAt(i).getUri());
        } else if (data.getData() != null) uris.add(data.getData());
        if (uris.isEmpty()) return;
        int first = timeline.clips.size();
        if (request == VIDEO && first + uris.size() > Timeline.MAX_CLIPS) {
            notice("До 80 фрагментов в проекте");
            return;
        }
        Timeline next = new Timeline(timeline);
        busy("Копируем файлы…", false);
        worker.execute(() -> {
            List<File> added = new ArrayList<>();
            try {
                for (Uri uri : uris) {
                    Timeline.Cut cut = media.copyIn(uri, request == VIDEO, media.sources);
                    added.add(new File(media.sources, cut.file));
                    if (request == AUDIO) {
                        next.audio = cut;
                        break;
                    }
                    next.add(cut);
                }
                ui.post(() -> {
                    if (isDestroyed()) return;
                    done();
                    commit(next, request == VIDEO ? first : selected);
                });
            } catch (Exception failure) {
                for (File file : added) file.delete();
                ui.post(() -> {
                    if (isDestroyed()) return;
                    done();
                    notice("Импорт прерван. Проверьте формат и место. До 1 ГиБ и 6 часов на файл");
                });
            }
        });
    }

    private void busy(String text, boolean cancellable) {
        AlertDialog.Builder dialog = new AlertDialog.Builder(this).setMessage(text).setCancelable(false);
        if (cancellable) dialog.setNegativeButton("Остановить", (d, w) -> cancelExport());
        progress = dialog.show();
    }

    private void done() {
        if (progress != null) progress.dismiss();
        progress = null;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void export() {
        if (timeline.clips.isEmpty()) {
            notice("Сначала добавьте видео");
            return;
        }
        releasePreview();
        temp = new File(getCacheDir(), "render-" + UUID.randomUUID() + ".mp4");
        busy("Экспорт MP4…", true);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        try {
            encoder = new Transformer.Builder(this).setVideoMimeType(MimeTypes.VIDEO_H264)
                    .setAudioMimeType(MimeTypes.AUDIO_AAC).setUsePlatformDiagnostics(false)
                    .addListener(new Transformer.Listener() {
                        @Override public void onCompleted(Composition composition, ExportResult result) {
                            encoder = null;
                            File movie = temp;
                            temp = null;
                            done();
                            busy("Сохраняем в галерею…", false);
                            worker.execute(() -> publish(movie));
                        }
                        @Override public void onError(Composition composition, ExportResult result,
                                ExportException error) {
                            encoder = null;
                            cancelExport();
                            notice("Экспорт прерван • " + error.getErrorCodeName());
                        }
                    }).build();
            encoder.start(Movie.create(media.sources, timeline), temp.getAbsolutePath());
            updateProgress();
        } catch (RuntimeException failure) {
            cancelExport();
            notice("Не удалось начать экспорт");
        }
    }

    private void updateProgress() {
        if (encoder == null) return;
        ProgressHolder holder = new ProgressHolder();
        if (encoder.getProgress(holder) == Transformer.PROGRESS_STATE_AVAILABLE) {
            progress.setMessage("Экспорт MP4   " + holder.progress + "%");
        }
        ui.postDelayed(this::updateProgress, 500);
    }

    private void publish(File movie) {
        String result;
        try {
            result = "Готово  •  Movies/Reel Studio/" + media.publish(movie);
        } catch (Exception failure) {
            result = "Ошибка сохранения MP4. Проверьте свободное место";
        } finally {
            movie.delete();
        }
        String message = result;
        ui.post(() -> {
            if (isDestroyed()) return;
            done();
            notice(message);
            preview();
        });
    }

    private void cancelExport() {
        if (encoder != null) encoder.cancel();
        encoder = null;
        if (temp != null) temp.delete();
        temp = null;
        done();
        preview();
    }

    @Override protected void onStop() {
        if (player != null) player.pause();
        super.onStop();
    }

    @Override protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (encoder != null) encoder.cancel();
        if (temp != null) temp.delete();
        done();
        worker.shutdownNow();
        releasePreview();
        super.onDestroy();
    }
}
