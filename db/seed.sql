-- Seed: 4 teams, 4 projects (A–D), TinyLlama + Phi3 Mini API keys (test data).

INSERT INTO teams (name) VALUES
    ('Team Alpha'),
    ('Team Beta'),
    ('Team Gamma'),
    ('Team Delta')
ON CONFLICT (name) DO NOTHING;

INSERT INTO projects (team_id, name)
SELECT t.id, p.name
FROM (VALUES
    ('Team Alpha', 'Project A'),
    ('Team Beta', 'Project B'),
    ('Team Gamma', 'Project C'),
    ('Team Delta', 'Project D')
) AS p(team_name, name)
JOIN teams t ON t.name = p.team_name
ON CONFLICT (team_id, name) DO NOTHING;

INSERT INTO api_keys (
    key_id, secret_preview, team_id, project_id, user_name, model,
    token_limit, tokens_used, status,
    prompt_tokens, completion_tokens, total_tokens, request_count, avg_latency_ms
)
SELECT
    v.key_id, v.secret_preview, t.id, pr.id, v.user_name, v.model,
    v.token_limit, v.tokens_used, v.status,
    v.prompt_tokens, v.completion_tokens, v.total_tokens, v.request_count, v.avg_latency_ms
FROM (VALUES
    ('tinyllama-key-1', 'sk-tiny-A-****', 'Team Alpha', 'Project A', 'Project A', 'tinyllama',
     10000000, 16977, 'active', 12450, 4530, 16980, 142, 312.5),
    ('tinyllama-key-2', 'sk-tiny-B-****', 'Team Beta', 'Project B', 'Project B', 'tinyllama',
     5001000, 0, 'disabled', 0, 0, 0, 0, 0),
    ('phi3-key-1', 'sk-phi3-C-****', 'Team Gamma', 'Project C', 'Project C', 'phi3:mini',
     100000, 8420, 'active', 6100, 2320, 8420, 89, 428.2),
    ('phi3-key-2', 'sk-phi3-D-****', 'Team Delta', 'Project D', 'Project D', 'phi3:mini',
     10000000, 125500, 'active', 98200, 27200, 125400, 1204, 385.7)
) AS v(key_id, secret_preview, team_name, project_name, user_name, model,
       token_limit, tokens_used, status,
       prompt_tokens, completion_tokens, total_tokens, request_count, avg_latency_ms)
JOIN teams t ON t.name = v.team_name
JOIN projects pr ON pr.team_id = t.id AND pr.name = v.project_name
ON CONFLICT (key_id) DO UPDATE SET
    user_name = COALESCE(NULLIF(api_keys.user_name, ''), EXCLUDED.user_name),
    tokens_used = EXCLUDED.tokens_used,
    prompt_tokens = EXCLUDED.prompt_tokens,
    completion_tokens = EXCLUDED.completion_tokens,
    total_tokens = EXCLUDED.total_tokens,
    request_count = EXCLUDED.request_count,
    avg_latency_ms = EXCLUDED.avg_latency_ms,
    status = EXCLUDED.status,
    updated_at = NOW();

INSERT INTO usage_events (api_key_id, team_name, project_name, model, prompt_tokens, completion_tokens, total_tokens, latency_ms)
SELECT k.id, v.team_name, v.project_name, v.model, v.pt, v.ct, v.total, v.lat
FROM (VALUES
    ('tinyllama-key-1', 'Team Alpha', 'Project A', 'tinyllama', 120, 45, 165, 280.0),
    ('phi3-key-1', 'Team Gamma', 'Project C', 'phi3:mini', 90, 30, 120, 410.0),
    ('phi3-key-2', 'Team Delta', 'Project D', 'phi3:mini', 200, 80, 280, 360.0)
) AS v(key_id, team_name, project_name, model, pt, ct, total, lat)
JOIN api_keys k ON k.key_id = v.key_id
WHERE NOT EXISTS (SELECT 1 FROM usage_events LIMIT 1);
