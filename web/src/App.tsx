import { useEffect } from "react";
import { Route, Routes } from "react-router";
import { ServicesContext, type Services } from "./live/services";
import { whileShown } from "./live/whileShown";
import { ROUTES } from "./routes";
import { Layout } from "./ui/Layout";
import { NotFoundPage } from "./ui/NotFoundPage";

/** The app, inside whatever router it is given. */
export function App({ services }: { services: Services }) {
  useEffect(() => whileShown(() => services.changes.start(), window), [services]);
  return (
    <ServicesContext value={services}>
      <Layout entries={ROUTES}>
        <Routes>
          {ROUTES.map(({ path, title, Page }) => (
            <Route key={path} path={path} element={<Page title={title} />} />
          ))}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Layout>
    </ServicesContext>
  );
}
