import { STATUS_LABELS } from "../lib/cases";

export default function Status({ value }: { value: string }) {
  return <span className={`status status-${value}`}>{STATUS_LABELS[value] ?? value}</span>;
}
