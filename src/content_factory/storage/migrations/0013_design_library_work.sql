-- What the owner, the researcher and the director do with the design library.

-- A picture the owner uploaded comes from no address.
ALTER TABLE design_pictures DROP CONSTRAINT design_pictures_check;
ALTER TABLE design_pictures ADD CHECK (source IS NULL OR kind = 'reference');

-- A job is for an idea's brief or for a proposed design of the library.
ALTER TABLE design_jobs
    ALTER COLUMN idea_slug DROP NOT NULL,
    ADD COLUMN design_id text,
    ADD CHECK (num_nonnulls(idea_slug, design_id) = 1);
CREATE UNIQUE INDEX design_jobs_one_open_per_design
    ON design_jobs (channel_id, design_id)
    WHERE status NOT IN ('approved', 'rejected');

-- A serial may be tied to a design of the library before it has a job.
ALTER TABLE design_ties
    ALTER COLUMN design_job_id DROP NOT NULL,
    ADD COLUMN design_id text,
    ADD CHECK (num_nonnulls(design_job_id, design_id) >= 1),
    ADD CHECK (state <> 'waiting' OR design_job_id IS NOT NULL);

-- The proposed designs an analysis saves, fixed like its ideas.
ALTER TABLE trend_analyses ADD COLUMN designs jsonb;

-- The design the owner chose when approving a vision.
ALTER TABLE decisions ADD COLUMN choice text;
