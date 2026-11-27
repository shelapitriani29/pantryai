-- ============================================================================
-- PantryAI — Supabase PostgreSQL Row Level Security (RLS) & Storage Policies
-- Jalankan SQL ini di Supabase SQL Editor setelah migrasi skema & data selesai.
-- ============================================================================

-- 1. Aktifkan RLS pada seluruh tabel milik pengguna
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE pantry_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE recipes ENABLE ROW LEVEL SECURITY;
ALTER TABLE recipe_ingredients ENABLE ROW LEVEL SECURITY;
ALTER TABLE cooking_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE favorite_recipes ENABLE ROW LEVEL SECURITY;
ALTER TABLE recipe_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE recipe_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE meal_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE meal_plan_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE shopping_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE shopping_list_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_recipes ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_recipe_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_recipe_ingredients ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_recipe_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_recipe_tips ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_action_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_action_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_ai_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_generator_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_generator_results ENABLE ROW LEVEL SECURITY;

-- Helper: ambil user_id sesi aplikasi atau Supabase auth UID (untuk akses langsung client)
CREATE OR REPLACE FUNCTION pantryai_current_user_id() RETURNS INTEGER AS $$
BEGIN
  RETURN NULLIF(current_setting('app.current_user_id', true), '')::INTEGER;
EXCEPTION WHEN OTHERS THEN
  RETURN NULL;
END;
$$ LANGUAGE plpgsql STABLE;

-- 2. Kebijakan isolasi per pengguna (SELECT, INSERT, UPDATE, DELETE)
CREATE POLICY users_self_policy ON users
  USING (id = pantryai_current_user_id())
  WITH CHECK (id = pantryai_current_user_id());

CREATE POLICY user_prefs_owner_policy ON user_preferences
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY pantry_owner_policy ON pantry_items
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY recipes_owner_or_curated_select ON recipes
  FOR SELECT USING (is_curated = true OR user_id = pantryai_current_user_id());
CREATE POLICY recipes_owner_insert ON recipes
  FOR INSERT WITH CHECK (user_id = pantryai_current_user_id());
CREATE POLICY recipes_owner_update ON recipes
  FOR UPDATE USING (user_id = pantryai_current_user_id()) WITH CHECK (user_id = pantryai_current_user_id());
CREATE POLICY recipes_owner_delete ON recipes
  FOR DELETE USING (user_id = pantryai_current_user_id());

CREATE POLICY recipe_images_access ON recipe_images
  USING (EXISTS (SELECT 1 FROM recipes r WHERE r.id = recipe_images.recipe_id AND (r.is_curated = true OR r.user_id = pantryai_current_user_id())))
  WITH CHECK (EXISTS (SELECT 1 FROM recipes r WHERE r.id = recipe_images.recipe_id AND r.user_id = pantryai_current_user_id()));

CREATE POLICY favorites_owner_policy ON favorite_recipes
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY recipe_history_owner_policy ON recipe_history
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY meal_plans_owner_policy ON meal_plans
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY meal_plan_items_owner_policy ON meal_plan_items
  USING (EXISTS (SELECT 1 FROM meal_plans mp WHERE mp.id = meal_plan_items.meal_plan_id AND mp.user_id = pantryai_current_user_id()))
  WITH CHECK (EXISTS (SELECT 1 FROM meal_plans mp WHERE mp.id = meal_plan_items.meal_plan_id AND mp.user_id = pantryai_current_user_id()));

CREATE POLICY shopping_lists_owner_policy ON shopping_lists
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY shopping_list_items_owner_policy ON shopping_list_items
  USING (EXISTS (SELECT 1 FROM shopping_lists sl WHERE sl.id = shopping_list_items.shopping_list_id AND sl.user_id = pantryai_current_user_id()))
  WITH CHECK (EXISTS (SELECT 1 FROM shopping_lists sl WHERE sl.id = shopping_list_items.shopping_list_id AND sl.user_id = pantryai_current_user_id()));

CREATE POLICY conversations_owner_policy ON conversations
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY chat_messages_owner_policy ON chat_messages
  USING (EXISTS (SELECT 1 FROM conversations c WHERE c.id = chat_messages.conversation_id AND c.user_id = pantryai_current_user_id()))
  WITH CHECK (EXISTS (SELECT 1 FROM conversations c WHERE c.id = chat_messages.conversation_id AND c.user_id = pantryai_current_user_id()));

CREATE POLICY chat_recipes_owner_policy ON chat_recipes
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY chat_recipe_images_owner_policy ON chat_recipe_images
  USING (EXISTS (SELECT 1 FROM chat_recipes cr WHERE cr.id = chat_recipe_images.chat_recipe_id AND cr.user_id = pantryai_current_user_id()))
  WITH CHECK (EXISTS (SELECT 1 FROM chat_recipes cr WHERE cr.id = chat_recipe_images.chat_recipe_id AND cr.user_id = pantryai_current_user_id()));

CREATE POLICY ai_action_logs_owner_policy ON ai_action_logs
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY ai_action_settings_owner_policy ON ai_action_settings
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY pending_ai_actions_owner_policy ON pending_ai_actions
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY ai_generator_history_owner_policy ON ai_generator_history
  USING (user_id = pantryai_current_user_id())
  WITH CHECK (user_id = pantryai_current_user_id());

CREATE POLICY ai_generator_results_owner_policy ON ai_generator_results
  USING (EXISTS (SELECT 1 FROM ai_generator_history h WHERE h.id = ai_generator_results.history_id AND h.user_id = pantryai_current_user_id()))
  WITH CHECK (EXISTS (SELECT 1 FROM ai_generator_history h WHERE h.id = ai_generator_results.history_id AND h.user_id = pantryai_current_user_id()));

-- 3. Supabase Storage Bucket & Policies (pantryai-recipes)
INSERT INTO storage.buckets (id, name, public)
VALUES ('pantryai-recipes', 'pantryai-recipes', true)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "PantryAI Recipe Images Public Read" ON storage.objects
  FOR SELECT USING (bucket_id = 'pantryai-recipes');

CREATE POLICY "PantryAI Recipe Images Owner Write" ON storage.objects
  FOR INSERT WITH CHECK (
    bucket_id = 'pantryai-recipes'
    AND (auth.role() = 'service_role' OR (storage.foldername(name))[2] = auth.uid()::text)
  );

CREATE POLICY "PantryAI Recipe Images Owner Delete" ON storage.objects
  FOR DELETE USING (
    bucket_id = 'pantryai-recipes'
    AND (auth.role() = 'service_role' OR (storage.foldername(name))[2] = auth.uid()::text)
  );
