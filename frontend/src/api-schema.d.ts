// 由 pnpm gen:types 生成。
export type paths = Record<string, never>;
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** ActiveTaskResponse */
        ActiveTaskResponse: {
            /** Id */
            id: string;
            /** Session Id */
            session_id: string;
            /**
             * State
             * @enum {string}
             */
            state: "queued" | "running";
            /** Sent At */
            sent_at: string;
            /** Question */
            question: string;
        };
        /** ConversationResponse */
        ConversationResponse: {
            /** Id */
            id: string;
            /** Turns */
            turns: components["schemas"]["TurnResponse"][];
            /** Title */
            title?: string;
            /** Group */
            group?: string | null;
            /** Pinned */
            pinned?: boolean;
            /** Archived */
            archived?: boolean;
            /** Search Excerpt */
            search_excerpt?: string;
        };
        /** EvidenceResponse */
        EvidenceResponse: {
            /** Url */
            url?: string;
            /** Label */
            label: string;
            /** Excerpt */
            excerpt?: string;
        };
        /** HistoryResponse */
        HistoryResponse: {
            /** Conversations */
            conversations: components["schemas"]["ConversationResponse"][];
            /** Next Offset */
            next_offset: number | null;
        };
        /** ModelDiscoveryItem */
        ModelDiscoveryItem: {
            /** Id */
            id: string;
            /** Context Window */
            context_window?: number;
            /** Max Output */
            max_output?: number;
        };
        /** ModelDiscoveryResponse */
        ModelDiscoveryResponse: {
            /** Models */
            models: components["schemas"]["ModelDiscoveryItem"][];
        };
        /** ModelListResponse */
        ModelListResponse: {
            /** Default */
            default: string;
            /** Models */
            models: components["schemas"]["ModelResponse"][];
        };
        /** ModelResponse */
        ModelResponse: {
            /** Id */
            id: string;
            /** Label */
            label: string;
            /** Model */
            model: string;
            /** Provider */
            provider: string;
            /** Base Url */
            base_url: string;
            /** Context Window */
            context_window: number;
            /** Max Output */
            max_output: number;
            /** Compact Threshold */
            compact_threshold: number;
            /** Supports Thinking */
            supports_thinking: boolean;
            /** Builtin */
            builtin: boolean;
            /** Has Key */
            has_key: boolean;
        };
        /** ResearchTaskResponse */
        ResearchTaskResponse: {
            /** Id */
            id: string;
            /** Session Id */
            session_id: string;
            /**
             * State
             * @enum {string}
             */
            state: "queued" | "running" | "completed" | "cancelled" | "failed";
            /** Events */
            events: components["schemas"]["TaskEventResponse"][];
            /**
             * Mode
             * @enum {string}
             */
            mode?: "answer" | "research";
            /** Revision */
            revision?: number;
            /** Notice */
            notice?: string;
            /** Markdown */
            markdown: string;
            /** Chat Reply */
            chat_reply?: string;
            /** Reply Points */
            reply_points?: string[];
            /** Reply Caveat */
            reply_caveat?: string;
            /** Reply Follow Ups */
            reply_follow_ups?: string[];
            /**
             * Reply Style
             * @enum {string}
             */
            reply_style?: "warm" | "concise" | "professional" | "friendly" | "calm";
            /** Model */
            model?: string;
            /** Draft */
            draft?: string;
            /** Files */
            files: string[];
            /** Sent At */
            sent_at?: string;
            /** Markdown Normalized */
            markdown_normalized?: boolean;
            /** Evidence */
            evidence?: {
                [key: string]: components["schemas"]["EvidenceResponse"];
            };
            usage?: components["schemas"]["TokenUsageResponse"];
        };
        /** TaskEventResponse */
        TaskEventResponse: {
            /** Kind */
            kind: string;
            /** Message */
            message: string;
            /**
             * Phase
             * @enum {string}
             */
            phase?: "parsing" | "done" | "failed";
            /** Tool */
            tool?: string;
            /** Step Id */
            step_id?: number;
            /** Sources Count */
            sources_count?: number;
            /** Source Url */
            source_url?: string;
            /** Duration Ms */
            duration_ms?: number;
            /** At */
            at?: string;
            /** Summary Chars */
            summary_chars?: number;
            /** Summary Tokens */
            summary_tokens?: number;
            /** Tail Turns */
            tail_turns?: number;
            /** Tail Tokens */
            tail_tokens?: number;
            /** Baseline Tokens */
            baseline_tokens?: number;
            /** After Turn */
            after_turn?: boolean;
            /** Usage Before Reset */
            usage_before_reset?: number;
        };
        /** TaskQueueResponse */
        TaskQueueResponse: {
            /** Tasks */
            tasks: components["schemas"]["ActiveTaskResponse"][];
        };
        /** TokenUsageResponse */
        TokenUsageResponse: {
            /** Input Tokens */
            input_tokens: number;
            /** Output Tokens */
            output_tokens: number;
        };
        /** TurnResponse */
        TurnResponse: {
            /** Question */
            question: string;
            /** Attachments */
            attachments: string[];
            task: components["schemas"]["ResearchTaskResponse"];
            /** Timerange */
            timeRange?: string;
            /** Upload Id */
            upload_id?: string;
        };
        /** UploadCatalogResponse */
        UploadCatalogResponse: {
            /** Uploads */
            uploads: components["schemas"]["UploadResponse"][];
            /** Next Offset */
            next_offset: number | null;
        };
        /** UploadResponse */
        UploadResponse: {
            /** Upload Id */
            upload_id: string;
            /** Session Id */
            session_id: string;
            /** Name */
            name: string;
            /** Size */
            size: number;
            /** Created At */
            created_at: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
