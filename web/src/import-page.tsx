import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type ImportExport, type Imports, type Overview, api } from "./api";
import { randomId } from "./edits";
import { count, fileSize } from "./format";
import { WriteHelp } from "./manual";
import { importProblem, importText, resultLines, unknownText, wanted } from "./import-text";
import { PageHeader } from "./page-header";
import { Dialog } from "./selection";
import { t } from "./i18n";

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** Exports from a cloud. The run has compared them, and copies what somebody confirms here. */
export function ImportPage({ areas, state, onError }: Props) {
  const [found, setFound] = useState<Imports | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  const load = useCallback(() => api.imports().then(setFound, onError), [onError]);
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, load]);

  async function stop(id: string) {
    setBusy(true);
    setProblem("");
    await api.stopImport(id).catch((error) => setProblem(importProblem(error)));
    await load();
    setBusy(false);
  }

  const areaName = (id: string) => areas.find((area) => area.id === id)?.name ?? id;
  const isOpen = ({ area, name }: ImportExport) =>
    found?.requests.some(
      (request) => request.area === area && request.export === name && !request.finished && !request.withdrawn,
    ) ?? false;
  return (
    <main class="tasks" aria-busy={!found && state !== undefined}>
      <PageHeader title={t("Import")} back={["#tasks", t("Tasks")]} />
      <p class="dim">
        {t("Picstead compares exports from Google Photos or iCloud with your photos. Only when you confirm it does the next run copy what is missing. The export itself stays as it is.")}
      </p>
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      {found?.requests.map((request) => (
        <section key={request.id} class="task">
          {importText(request).map((text, index) => (
            <p key={text} class={index ? "warning" : undefined}>
              {text}
            </p>
          ))}
          <WriteHelp blocked={request.finished || request.withdrawn ? null : request.blocked} />
          {areas.length > 1 && <p class="dim">{areaName(request.area)}</p>}
          {!request.finished && !request.withdrawn && (
            <button type="button" disabled={busy} onClick={() => void stop(request.id)}>
              {request.copied ? t("Pause") : t("Withdraw")}
            </button>
          )}
        </section>
      ))}
      {found && !found.exports.length && (
        <p role="status">
          {found.areas.length
            ? t("No export found. Unpack it into a folder of its own in {names} within the folder for imports. The next run checks it.", { names: found.areas
                .map((area) => t("“{text}”", { text: area }))
                .join(t(" or ")) })
            : t("The configuration does not allow imports into your areas.")}
        </p>
      )}
      {found?.exports.map((one) => (
        <section key={`${one.area}/${one.name}`} class="task">
          <h2>{one.name}</h2>
          <p class="dim">
            {areas.length > 1 && t("For {area}. ", { area: areaName(one.area) })}
            {one.checked < one.total
              ? t("{checked} of {total} checked. The next run continues.", { checked: one.checked, total: count(one.total, t("file"), t("files")) })
              : t("{total} checked.", { total: count(one.total, t("file"), t("files")) })}
          </p>
          {one.packed > 0 && (
            <p class="warning">
              {count(one.packed, t("archive is not unpacked yet and is missing here."), t("archives are not unpacked yet and are missing here."))}
            </p>
          )}
          <ul>
            {resultLines(one).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {unknownText(one) && <p class="dim">{unknownText(one)}</p>}
          {one.digest && !isOpen(one) && <Confirm one={one} area={areaName(one.area)} onDone={load} />}
        </section>
      ))}
    </main>
  );
}

interface ConfirmProps {
  one: ImportExport;
  area: string;
  onDone: () => Promise<void>;
}

function Confirm({ one, area, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { files, size } = wanted(one);
  const what = count(files, t("file"), t("files"));
  if (!files) return null;

  async function start() {
    setBusy(true);
    setProblem("");
    try {
      await api.startImport({ id: randomId(), area: one.area, export: one.name, digest: one.digest });
      setAsking(false);
    } catch (error) {
      setProblem(importProblem(error));
    }
    await onDone();
    setBusy(false);
  }

  return (
    <p>
      <button type="button" class="primary" onClick={() => setAsking(true)}>
        {t("Import {files}", { files: what })}
        <span class="hidden"> {t("from {name}", { name: one.name })}</span>
      </button>
      {asking && (
        <Dialog title={t("Really import?")} onClose={() => setAsking(false)}>
          <p>
            {t("The next run copies {files} ({size}) to the area {area}, into the folder “Import/{name}”. Existing files stay as they are.", { files: what, size: fileSize(size), area, name: one.name })}
          </p>
          {one.results.better && (
            <p class="dim">
              {t("If a version is larger than the existing one, both are there afterwards. Under “Duplicate photos” you decide which one stays.")}
            </p>
          )}
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" class="primary" disabled={busy} onClick={() => void start()}>
              {t("Import now")}
            </button>
          </p>
        </Dialog>
      )}
    </p>
  );
}
