# Motion graphics in chat

Import a logo as a still image in **Медиа**. In **Чат** ask `Анимируй логотип и текст «Старт» слева с 1 с на 3 с`. Check the proposed layers and choose **Применить**. The editor redraws the canvas and selects the title. Reopen chat with either layer selected and ask `Замени текст на «Финиш», цвет #FFD966, снизу на 1 с позже`. Save the project when ready. Each approval is one undo step.

With several imported images, select an image clip first or use **Инструменты → Графика → Графика из чата** to choose the logo. **Посмотреть** loops an isolated sketch of up to five seconds. Check line wrapping, image framing, masks and effects on the main canvas. Omit the logo for text alone. New animations default to the selected interval or three seconds at the playhead.

Use one quoted phrase for the new copy. The local parser supports Russian and English commands such as `animate title "Start" from the right at 2s for 4s`, `blue, font size 52`, `spin over 0.6s`, `faster`, `1 second earlier` and `static`. Other entrances include slide from any edge, fade and pop. Use decimal seconds and #RRGGBB for exact colours. Check the proposal for unrecognised details.

## CLI

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tool_motion_chat.py" edit.json \
  'Animate logo with title "Welcome" from left at 1s for 3s' \
  --logo 'brand mark.png' --then 'Замени на «Старт», справа, #FFD966' \
  --out 'review/new edit.json'
```

The logo path is relative to the source project. Pass `--clip ID` to revise a saved graphic. Repeat `--then` to revise the previous result. Choose a new output file.

The result uses native image and text clips, linked by their generated IDs. Timing and movement updates affect both. A different entrance replaces position, scale, rotation and opacity keys and clears fade-in. Duration changes stretch existing keys. Text and colour edits leave movement intact. Inspect other clips for overlaps after moving a layer. The parser cannot edit flattened video, run JSX or load files from a prompt.
