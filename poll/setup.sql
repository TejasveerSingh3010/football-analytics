-- Voting for "Who will win?". Paste into the Supabase SQL editor and press Run. Safe to run again.
create table if not exists public.votes (
  match_id bigint not null check (match_id between 1 and 9999999999),
  voter uuid not null,
  pick smallint not null check (pick between 0 and 2),        -- 0 home, 1 draw, 2 away
  at timestamptz not null default now(),
  primary key (match_id, voter)
);
alter table public.votes enable row level security;            -- no policies: nobody can read or write the table directly
revoke all on public.votes from public, anon, authenticated;

-- Totals for one match. Votes made after kick-off are never counted.
create or replace function public.poll(m bigint, kick timestamptz) returns json
language sql stable security definer set search_path = '' as $$
  select json_build_array(count(*) filter (where pick = 0), count(*) filter (where pick = 1), count(*) filter (where pick = 2))
  from public.votes where match_id = m and at < kick
$$;

-- One vote per browser and match; voting again before kick-off changes it.
create or replace function public.cast_vote(m bigint, kick timestamptz, v uuid, p smallint) returns json
language plpgsql security definer set search_path = '' as $$
begin
  if now() >= kick or kick > now() + interval '15 days' then raise exception 'Voting is closed for this match'; end if;
  insert into public.votes (match_id, voter, pick) values (m, v, p)
  on conflict (match_id, voter) do update set pick = excluded.pick, at = now();
  return public.poll(m, kick);
end $$;

revoke all on function public.poll(bigint, timestamptz) from public;
revoke all on function public.cast_vote(bigint, timestamptz, uuid, smallint) from public;
grant execute on function public.poll(bigint, timestamptz) to anon, authenticated;
grant execute on function public.cast_vote(bigint, timestamptz, uuid, smallint) to anon, authenticated;
