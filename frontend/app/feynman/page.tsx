import FeynmanForm from "@/components/FeynmanForm";
import Icon from "@/components/Icon";
import ProblemNote from "@/components/ProblemNote";
import { getNotions } from "@/lib/api";
import { demoExplanations, isDemo } from "@/lib/demo";
import { getSession } from "@/lib/lang";

export default async function FeynmanPage({ searchParams }: { searchParams: Promise<{ notion?: string }> }) {
  const { lang, t, course, account } = await getSession();
  if (!course) return <ProblemNote problem="api" t={t} />;
  const { notion } = await searchParams;
  const notions = await getNotions(lang, course.id);
  return (
    <div className="page">
      <header className="page-head">
        <span className="eyebrow">{course.title}</span>
        <h1>{t.feynman.title}</h1>
        <p className="lede">{t.feynman.lede}</p>
      </header>
      {notions.length > 0 ? (
        <FeynmanForm
          key={course.id}
          notions={notions}
          lang={lang}
          t={t}
          course={course.id}
          initialNotion={notion}
          examples={isDemo() ? demoExplanations(course.id) : undefined}
          signedIn={account !== null || isDemo()}
        />
      ) : (
        <p className="callout">
          <Icon name="info" />
          <span>
            {t.map.noNotions}
            <code className="code">uv run python -m course.add {course.id}</code>
          </span>
        </p>
      )}
    </div>
  );
}
