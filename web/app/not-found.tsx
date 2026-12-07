import Link from "next/link";

export default function NotFound() {
  return (
    <div className="empty">
      <h2>This problem is no longer on the radar</h2>
      <p>It may have merged into another problem or aged out of the 60-day window.</p>
      <Link href="/" className="btn btn-primary">See all problems</Link>
    </div>
  );
}
