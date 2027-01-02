import { LANGUAGES, type Language, choose, language, t } from "./i18n";

/** Applies to this device, like the language of the browser without it */
export function LanguageChoice() {
  return (
    <label>
      {t("Language")}
      <select value={language} onChange={(event) => choose(event.currentTarget.value as Language)}>
        {LANGUAGES.map(([id, name]) => (
          <option key={id} value={id} lang={id}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}
