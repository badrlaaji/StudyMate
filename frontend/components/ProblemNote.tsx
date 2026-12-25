import Icon from "@/components/Icon";
import type { Dict } from "@/lib/i18n";
import { canRetry, fixCommand, type Problem } from "@/lib/request";

type Props = { problem: Problem; course?: string; t: Dict; onRetry?: () => void };

// What went wrong, the command that fixes it, and a button to try again.
export default function ProblemNote({ problem, course = "", t, onRetry }: Props) {
  const command = fixCommand(problem, course);
  return (
    <div className="callout callout-warn" role="alert">
      <Icon name="alert" />
      <div className="problem">
        <p>{t.problems.texts[problem]}</p>
        {command && <code className="code">{command}</code>}
        {onRetry && canRetry(problem) && (
          <button type="button" className="btn btn-sm btn-secondary" onClick={onRetry}>
            <Icon name="refresh" />
            {t.problems.retry}
          </button>
        )}
      </div>
    </div>
  );
}
