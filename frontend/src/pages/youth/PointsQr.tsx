import { useDashboardData } from "../../hooks/useDashboardData";
import { PointsQrCard } from "../../components/points/PointsQrCard";
import { Loading } from "../../components/feedback/Loading";
export function PointsQr() {
  const { data } = useDashboardData();
  if (!data?.profile) return <Loading />;
  return (
    <div className="page">
      <div className="page-title">
        <div>
          <span className="eyebrow">POINTS</span>
          <h2>Your points QR</h2>
          <p>
            Share this QR with people from the public so they can leave feedback
            about you. A youth worker reviews every request before points are
            added.
          </p>
        </div>
      </div>
      <PointsQrCard
        avatar={data.profile.avatar}
        tier={data.profile.milestoneTier}
      />
    </div>
  );
}
