export function CitationChip({
  label,
  onClick,
}: {
  label: string;
  onClick?: () => void;
}) {
  return (
    <span
      className="inline-flex cursor-pointer items-center rounded bg-blue-50 px-1.5 py-0.5 text-xs font-medium text-blue-700 hover:bg-blue-100"
      onClick={onClick}
    >
      {label}
    </span>
  );
}
