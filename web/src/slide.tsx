import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Info, type Photo, type RawFace, api, liveUrl, originalUrl, previewUrl } from "./api";
import { FaceNames } from "./face-names";
import { photoName } from "./format";
import { FaceFrames } from "./raw-data";
import { Play } from "./icons";
import { type Size, fit } from "./zoom";
import { t } from "./i18n";

/** Used until the size of a photo is known */
const UNKNOWN: Size = { width: 4, height: 3 };
/** Longest edge of the previews, see backend/nightly/analyzer.py */
const PREVIEW_EDGE = 2016;

interface Props {
  photo: Photo | undefined;
  rotation: number;
  tile: string | null | undefined;
  screen: Size;
  /** Height of the bar at the top, which must not cover the controls of a video */
  margin: number;
  sharp: boolean;
  faces?: Info["faces"];
  /** In the expert mode, in place of `faces` */
  rawFaces?: RawFace[];
  playing: boolean;
  onPlay: () => void;
  /** The video of a Live Photo has finished. */
  onEnd: () => void;
  onProblem: () => void;
}

/** One photo or video of the full-screen view */
export function Slide({ photo, screen, margin, playing, onPlay, onEnd, ...rest }: Props) {
  if (!photo) return null;
  const isVideo = photo[3] === 1;
  if (!photo[2] && !isVideo) return <p>{t("This photo is not readable.")}</p>;
  if (playing) {
    const room = { width: screen.width, height: screen.height - 2 * margin };
    return <Player photo={photo} rotation={rest.rotation} screen={room} onEnd={onEnd} />;
  }
  return (
    <>
      {photo[2] && <Picture key={photo[0]} photo={photo} screen={screen} {...rest} />}
      {isVideo && (
        <button type="button" class="play" aria-label={t("Play")} onClick={onPlay}>
          <Play />
        </button>
      )}
    </>
  );
}

type PictureProps = Omit<Props, "photo" | "margin" | "playing" | "onPlay" | "onEnd"> & { photo: Photo };

/**
 * The tile stands in until the preview is there. It shows the middle of the photo.
 * The original covers the preview as soon as someone zooms in far enough.
 */
function Picture({ photo, rotation, tile, screen, sharp, faces = [], rawFaces = [], onProblem }: PictureProps) {
  const [state, setState] = useState<"loading" | "loaded" | "failed">("loading");
  const [original, setOriginal] = useState<"loading" | "loaded" | "failed">("loading");
  const size = fit(sizeOf(photo, rotation), screen);
  const style = turned(size, rotation);
  return (
    <div
      class="frame"
      style={{
        width: `${size.width}px`,
        height: `${size.height}px`,
        backgroundColor: `#${photo[2]}`,
      }}
    >
      {tile && state !== "loaded" && (
        <img src={tile} alt="" class="stand-in" draggable={false} style={style} />
      )}
      {state === "failed" ? (
        <p>{t("The photo cannot be loaded at the moment.")}</p>
      ) : (
        <img
          src={previewUrl(photo)}
          alt={photoName(photo)}
          class={state}
          style={style}
          decoding="async"
          draggable={false}
          onLoad={() => setState("loaded")}
          onError={() => {
            setState("failed");
            onProblem();
          }}
        />
      )}
      {sharp && original !== "failed" && (
        // If it fails, the preview simply stays.
        <img
          src={originalUrl(photo)}
          alt=""
          class={original}
          style={style}
          decoding="async"
          draggable={false}
          onLoad={() => setOriginal("loaded")}
          onError={() => setOriginal("failed")}
        />
      )}
      {state === "loaded" && <FaceNames faces={faces} rotation={rotation} />}
      {state === "loaded" && <FaceFrames faces={rawFaces} rotation={rotation} />}
    </div>
  );
}

interface PlayerProps {
  photo: Photo;
  rotation: number;
  screen: Size;
  onEnd: () => void;
}

function Player({ photo, rotation, screen, onEnd }: PlayerProps) {
  const live = photo[3] === 0;
  const url = live ? liveUrl(photo) : originalUrl(photo);
  const [problem, setProblem] = useState("");
  const [measured, setMeasured] = useState<Size | null>(null);
  // Set only while mounted, so that a closed video never answers.
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!failed) return;
    let gone = false;
    void api.originalStatus(url).then((status) => {
      if (!gone) setProblem(problemText(status));
    });
    return () => {
      gone = true;
    };
  }, [failed, url]);
  useLayoutEffect(() => setFailed(false), [photo[0]]);

  if (failed) return <p role="alert">{problem}</p>;
  const known = photo[4] && photo[5] ? null : measured;
  const size = fit(known ? turnedSize(known, rotation) : sizeOf(photo, rotation), screen);
  return (
    <div class="frame" style={{ width: `${size.width}px`, height: `${size.height}px` }}>
      <video
        src={url}
        poster={photo[2] ? previewUrl(photo) : undefined}
        aria-label={photoName(photo)}
        style={turned(size, rotation)}
        controls={!live}
        onEnded={live ? onEnd : undefined}
        onClick={live ? onEnd : undefined}
        autoplay
        playsInline
        onLoadedMetadata={({ currentTarget: { videoWidth: width, videoHeight: height } }) => {
          if (width && height) setMeasured({ width, height });
        }}
        onError={() => setFailed(true)}
      />
    </div>
  );
}

function problemText(status: number): string {
  if (status === 200) return t("This browser cannot play the video.");
  if (status === 404) {
    return t("There is no playable version of this video yet. It will be made at night.");
  }
  return t("The video cannot be reached at the moment.");
}

/** Whether the screen shows more pixels than the preview has. */
export function needsOriginal(
  photo: Photo | undefined,
  rotation: number,
  screen: Size,
  scale: number,
): boolean {
  if (!photo?.[2] || photo[3] || Math.max(photo[4] ?? 0, photo[5] ?? 0) <= PREVIEW_EDGE) {
    return false;
  }
  const { width, height } = fit(sizeOf(photo, rotation), screen);
  return scale > 1 && Math.max(width, height) * scale * window.devicePixelRatio > PREVIEW_EDGE;
}

export function screenSize(): Size {
  return { width: window.innerWidth, height: window.innerHeight };
}

export function sizeOf(photo: Photo | undefined, rotation: number): Size {
  const known = photo?.[4] && photo[5] ? { width: photo[4], height: photo[5] } : UNKNOWN;
  return turnedSize(known, rotation);
}

function turnedSize({ width, height }: Size, rotation: number): Size {
  return rotation % 180 ? { width: height, height: width } : { width, height };
}

/** The frame has the final shape. What is inside turns around its middle. */
export function turned(frame: Size, rotation: number) {
  const { width, height } = turnedSize(frame, rotation);
  return {
    width: `${width}px`,
    height: `${height}px`,
    transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
  };
}
