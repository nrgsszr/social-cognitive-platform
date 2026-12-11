from __future__ import annotations
from collections import Counter
from core.social_schemas import SocialActionResult
class SocialBehaviorObserver:
    def summarize(self, results:list[SocialActionResult])->dict[str,int]:
        c=Counter(r.action.action_type for r in results if r.success)
        return {"posts_created":c["create_post"],"replies_created":c["reply"],"likes_given":c["like_post"],"reposts_created":c["repost"],"quotes_created":c["quote_post"],"no_op_count":c["no_op"],"follow_changes":c["follow"]+c["unfollow"]}
