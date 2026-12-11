# Social Actions and Events

Actions are proposed intentions; events are executed outcomes.

Supported actions: `CreatePostAction(agent_id, content)`, `ReplyAction(agent_id, target_post_id, content)`, `LikePostAction(agent_id, target_post_id)`, `RepostAction(agent_id, target_post_id)`, `QuotePostAction(agent_id, target_post_id, content)`, `FollowAction(agent_id, target_agent_id)`, `UnfollowAction(agent_id, target_agent_id)`, and `NoOpAction(agent_id)`.

Executed events: `PostCreatedEvent`, `ReplyCreatedEvent`, `PostLikedEvent`, `PostRepostedEvent`, `QuotePostCreatedEvent`, `FollowCreatedEvent`, and `FollowRemovedEvent`.

Validation is explicit. Unknown agents/posts, self-follow, repeated follow, invalid unfollow, and disabled actions return `ActionValidation(accepted=False, reason=...)`. Invalid actions do not mutate state. Baseline configuration disables follow/unfollow to hold topology fixed.
