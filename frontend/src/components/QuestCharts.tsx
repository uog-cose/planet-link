import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
} from "recharts";

type ChartDatum = Record<string, string | number>;

const tooltipStyle = {
  background: "var(--surface)",
  border: "1px solid var(--border)",
  borderRadius: 12,
  color: "var(--text)",
  boxShadow: "0 10px 30px var(--color-rgba-23-59-50-12)",
};

const palette = [
  "var(--accent)",
  "var(--accent2)",
  "var(--q-orange)",
  "var(--warm)",
  "var(--q-purple)",
];

export function ChallengeStatusChart({ data }: { data: ChartDatum[] }) {
  return (
    <div className="quest-chart quest-chart-challenges">
      <ResponsiveContainer width="100%" height={172}>
        <BarChart
          data={data}
          margin={{ top: 8, right: 8, left: -12, bottom: 4 }}
          barCategoryGap={18}
        >
          <CartesianGrid
            vertical={false}
            stroke="var(--border)"
            strokeDasharray="3 5"
          />
          <XAxis
            dataKey="label"
            tick={{ fill: "var(--text)", fontSize: 9, fontWeight: 800 }}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            allowDecimals={false}
            tick={{ fill: "var(--muted)", fontSize: 8 }}
            tickLine={false}
            axisLine={false}
            width={24}
          />
          <Tooltip
            contentStyle={tooltipStyle}
            cursor={{ fill: "var(--tile1)" }}
            formatter={(value: any) => [
              Number(value).toLocaleString(),
              "Challenges",
            ]}
          />
          <Bar dataKey="value" radius={[8, 8, 0, 0]} animationDuration={650}>
            {data.map((_, i) => (
              <Cell key={i} fill={palette[i % palette.length]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
