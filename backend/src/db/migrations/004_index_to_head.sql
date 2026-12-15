alter table repos drop column default_branch;
alter table index_jobs drop column before_sha;
alter table index_jobs drop column forced;
alter table index_jobs rename column after_sha to head_sha;
alter table index_jobs alter column head_sha drop not null;
