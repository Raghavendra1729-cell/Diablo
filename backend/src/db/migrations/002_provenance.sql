alter table repos add column third_party_paths text[];
alter table repos add column own_work bool not null default false;
