import Icon from "@/components/Icon";
import ProblemNote from "@/components/ProblemNote";
import QuizRunner from "@/components/QuizRunner";
import { courseProblem, getNotions } from "@/lib/api";
import { isDemo } from "@/lib/demo";
import { getSession } from "@/lib/lang";

export default async function QuizPage() {
  const { lang, t, course, account } = await getSession();
  if (!course) return <ProblemNote problem="api" t={t} />;
  const problem = courseProblem(course);
  const notions = await getNotions(lang, course.id);
  const names = Object.fromEntries(notions.map((notion) => [notion.id, notion.name]));
  return (
    <div className="page">
      <header className="page-head quiz">
        <span className="eyebrow">{course.title}</span>
        <h1>{t.quiz.title}</h1>
        <p className="lede">{t.quiz.lede}</p>
      </header>
      {problem && <ProblemNote problem={problem} course={course.id} t={t} />}
      {notions.length > 0 ? (
        <QuizRunner key={course.id} lang={lang} t={t} course={course.id} names={names} signedIn={account !== null || isDemo()} />
      ) : (
        <p className="callout quiz">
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
