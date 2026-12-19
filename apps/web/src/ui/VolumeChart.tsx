import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const TOOLTIP = { background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 8, color: "var(--ink)", fontSize: 13 };

/** Complaints per day, split by lane. Stacked, because the two lanes add up to the day's total. */
export default function VolumeChart({ data }: { data: { day: string; auto: number; human: number }[] }) {
  return (
    <div className="h-64" data-testid="volume-chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -16 }} barCategoryGap="20%">
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey="day" tickFormatter={day} tick={{ fill: "var(--muted)", fontSize: 12 }} tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} minTickGap={24} />
          <YAxis allowDecimals={false} tick={{ fill: "var(--muted)", fontSize: 12 }} tickLine={false} axisLine={false} />
          <Tooltip cursor={{ fill: "var(--raised)" }} contentStyle={TOOLTIP} labelFormatter={(v) => day(String(v))} />
          <Legend iconType="square" iconSize={10} formatter={(v) => <span style={{ color: "var(--muted)", fontSize: 13 }}>{v}</span>} />
          <Bar dataKey="auto" name="Automatic lane" stackId="lane" fill="var(--series-1)" stroke="var(--surface)" strokeWidth={2} maxBarSize={24} isAnimationActive={false} />
          <Bar dataKey="human" name="With an officer" stackId="lane" fill="var(--series-2)" stroke="var(--surface)" strokeWidth={2} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
