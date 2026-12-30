/**
 * A link to an address that strangers wrote, named by the host it leads to.
 * Anything but `http` and `https` stays plain text.
 */
export function ExternalLink({ address }: { address: string }) {
  const url = webAddressOf(address);
  if (url === null) return <span>{address}</span>;
  return (
    <a href={url.href} target="_blank" rel="noopener noreferrer">
      {url.host}
    </a>
  );
}

function webAddressOf(address: string): URL | null {
  const url = URL.parse(address);
  return url !== null && (url.protocol === "http:" || url.protocol === "https:") ? url : null;
}
