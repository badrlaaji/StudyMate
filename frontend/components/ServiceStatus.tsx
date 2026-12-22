import Icon from "@/components/Icon";
import type { Health } from "@/lib/api";
import type { Dict } from "@/lib/i18n";

// Which services answer (library page): open by itself when one of them is down.
export default function ServiceStatus({ health, t }: { health: Health | null; t: Dict }) {
  const S = t.services;
  const rows: [boolean, string, string][] = [
    [health !== null, S.api, S.apiDown],
    [health?.database ?? false, S.database, S.databaseDown],
    [health?.llm ?? false, S.llm, S.llmDown],
    [health?.spring ?? false, S.spring, S.springDown],
  ];
  const known = health ? rows : rows.slice(0, 1); // without the API, the others are unknown
  const allUp = known.every(([up]) => up);
  return (
    <details className="card services" open={!allUp}>
      <summary className={allUp ? "check-yes" : "check-warn"}>
        <Icon name={allUp ? "check" : "alert"} />
        {allUp ? S.allUp : S.someDown}
      </summary>
      <ul className="checklist">
        {known.map(([up, name, advice]) => (
          <li key={name} className={up ? "check-yes" : "check-warn"}>
            <Icon name={up ? "check" : "alert"} />
            <span>
              <strong>{name}</strong> {up ? S.up : advice}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}
