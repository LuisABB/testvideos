import { NavLink, Outlet } from "react-router-dom";

const LINKS = [
  ["/", "Inicio"],
  ["/video/nuevo", "Video"],
  ["/producto", "Reloj"],
  ["/historial", "Historial"],
  ["/dataset", "TRUE / FALSE"],
  ["/experimental/informe", "2.1 exp"],
  ["/ajustes", "Ajustes"],
];

export default function Layout() {
  return (
    <div className="shell">
      <header className="topbar">
        <NavLink to="/" className="brand">
          <strong>Marco</strong>
          <span>Antes de publicar</span>
        </NavLink>
        <nav className="nav">
          {LINKS.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </div>
  );
}
