import request from "@/utils/request";

export interface PublicSettings {
  llm_base_url: string;
  llm_model: string;
  embedding_model: string;
  qdrant_host: string;
  qdrant_port: number;
  qdrant_collection_name: string;
}

interface PublicSettingsResponse {
  success: boolean;
  settings: PublicSettings;
}

export async function getPublicSettings() {
  return request.get<PublicSettingsResponse, PublicSettingsResponse>("/settings/public");
}
