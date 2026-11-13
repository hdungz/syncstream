import { Fragment } from "react";
import { Link } from "react-router-dom";
import { Icon } from "./Icon";

/** Đường dẫn đầu trang: nút về trang chủ, rồi các cấp nối bằng mũi tên. Cấp cuối không có link. */
export function Trail({ items }: { items: { label: string; to?: string }[] }) {
  return (
    <nav className="trail" aria-label="Đường dẫn">
      <Link className="trail-home" to="/" aria-label="Trang chủ">
        <Icon name="home" size={18} />
      </Link>
      {items.map((item, index) => (
        <Fragment key={index}>
          <Icon name="chevron" size={16} className="trail-sep" />
          {item.to ? (
            <Link to={item.to}>{item.label}</Link>
          ) : (
            <span aria-current="page">{item.label}</span>
          )}
        </Fragment>
      ))}
    </nav>
  );
}
