import { Compass, LayoutDashboard } from "lucide-react";
import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="grid min-h-[60vh] place-items-center">
      <div className="panel max-w-md p-8 text-center">
        <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl border border-signal/25 bg-signal/[0.07] text-signal">
          <Compass size={22} />
        </span>
        <p className="mono mt-4 text-[10px] uppercase tracking-[0.2em] text-mist/50">Navigation error</p>
        <h2 className="mt-1 text-[18px] font-semibold text-frost">Module not found</h2>
        <p className="mt-1.5 text-[11.5px] leading-relaxed text-mist/70">
          This route is not part of the security console. Return to the operations overview to continue.
        </p>
        <Link to="/" className="btn btn-primary mt-4">
          <LayoutDashboard size={13} /> Operations overview
        </Link>
      </div>
    </div>
  );
}
