import { Link } from 'react-router'

interface ViewLinksProps {
  label: string
  links: { name: string; to: string; current: boolean }[]
}

/** Switches between views of one page. The choice is in the address, like the page number. */
export function ViewLinks({ label, links }: ViewLinksProps) {
  return (
    <nav className="view-links" aria-label={label}>
      {links.map(({ name, to, current }) => (
        <Link key={name} to={to} aria-current={current ? 'page' : undefined}>
          {name}
        </Link>
      ))}
    </nav>
  )
}
