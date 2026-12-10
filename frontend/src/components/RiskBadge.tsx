import { categoryLabel } from "../lib/format";

export default function RiskBadge({ category }: { category: string | null | undefined }) {
  const key = category || "info";
  return <span className={`badge ${key}`}>{categoryLabel(category)}</span>;
}
