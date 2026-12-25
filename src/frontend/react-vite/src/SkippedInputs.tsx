// The files an audit could not read. Shown above the verdict, because every
// number under it leaves these files out.
export interface SkippedInput {
  path: string;
  stage: string;
  reason: string;
}

export function SkippedInputs({ items }: { items: SkippedInput[] }) {
  if (items.length === 0) return null;
  return (
    <section className="skipped-inputs" role="alert">
      <strong>
        {items.length} {items.length === 1 ? "file" : "files"} could not be read; the numbers below leave{" "}
        {items.length === 1 ? "it" : "them"} out.
      </strong>
      <ul>
        {items.map((s) => (
          <li key={`${s.path}:${s.stage}`}>
            <code>{s.path}</code> · {s.stage} · {s.reason}
          </li>
        ))}
      </ul>
    </section>
  );
}
