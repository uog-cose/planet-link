/** A non-interactive progress strip showing which item of a rotation is on screen. */
export function Segments({
  count,
  index,
  ms,
}: {
  count: number;
  index: number;
  ms: number;
}) {
  if (count < 2) return null;
  return (
    <ol className="pb-segs" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <li
          key={i}
          data-state={i < index ? "done" : i === index ? "on" : "todo"}
        >
          {i === index && (
            <i key={`${index}-${count}`} style={{ animationDuration: `${ms}ms` }} />
          )}
        </li>
      ))}
    </ol>
  );
}
