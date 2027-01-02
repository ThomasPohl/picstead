import { useRef, useState } from "preact/hooks";
import { UNDATED } from "./api";
import { monthName } from "./format";
import { type Layout, sectionAt } from "./layout";
import { t } from "./i18n";

const KNOB = 52;
const YEAR_DISTANCE = 26;

interface Props {
  layout: Layout;
  /** Scroll position relative to the start of the timeline */
  top: number;
  screen: number;
  onJump: (top: number) => void;
}

/** The handle at the right edge that jumps to any month. */
export function Scrubber({ layout, top, screen, onJump }: Props) {
  const track = useRef<HTMLDivElement>(null);
  const [grip, setGrip] = useState<number | null>(null);

  const length = Math.max(1, (track.current?.clientHeight ?? screen) - KNOB);
  const range = Math.max(1, layout.height - screen);
  const position = Math.min(1, Math.max(0, top / range));
  const current = sectionAt(layout, Math.max(0, top) + 1);
  const month = layout.sections[current]?.month ?? "";

  function drag(event: PointerEvent) {
    if (grip === null || !track.current) return;
    const y = event.clientY - grip - track.current.getBoundingClientRect().top;
    onJump(Math.min(1, Math.max(0, y / length)) * range);
  }

  function step(event: KeyboardEvent) {
    const direction = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    const target = direction && layout.sections[current + direction];
    if (!target) return;
    event.preventDefault();
    onJump(target.top);
  }

  return (
    <div ref={track} class="scrubber">
      {grip !== null &&
        yearMarks(layout, range, length).map(({ year, y }) => (
          <span key={year} class="year" style={{ top: `${y + KNOB / 2}px` }}>
            {year}
          </span>
        ))}
      <div
        class="knob"
        role="slider"
        tabIndex={0}
        aria-label={t("Jump to a month")}
        aria-orientation="vertical"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(position * 100)}
        aria-valuetext={month && monthName(month)}
        style={{ transform: `translateY(${position * length}px)` }}
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId);
          setGrip(event.clientY - event.currentTarget.getBoundingClientRect().top);
        }}
        onPointerMove={drag}
        onPointerUp={() => setGrip(null)}
        onPointerCancel={() => setGrip(null)}
        onKeyDown={step}
      >
        <i aria-hidden="true">↕</i>
        {grip !== null && month && <b>{monthName(month)}</b>}
      </div>
    </div>
  );
}

/** Years next to the track, leaving out those that would overlap. */
export function yearMarks(layout: Layout, range: number, length: number) {
  const marks: { year: string; y: number }[] = [];
  let year = "";
  for (const section of layout.sections) {
    if (section.month.startsWith(year) && year) continue;
    if (section.month === UNDATED) break; // the label at the handle says so
    year = section.month.slice(0, 4);
    const y = Math.min(1, section.top / range) * length;
    const last = marks.at(-1);
    if (!last || y - last.y >= YEAR_DISTANCE) marks.push({ year, y });
  }
  return marks;
}
