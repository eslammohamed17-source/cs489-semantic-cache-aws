#!/usr/bin/env bash
# One IAM user per team member (rubric B4), all in the group semcache-team, whose policy
# (semcache-team-policy, created by the stack) only lets members view the project, read the data lake,
# start/stop/connect to the project instances and change their own password.
#   ./infra/aws/team.sh eslam.mohamed mazen.ibrahim member3 member4
# No password is set here: the account owner enables console access for each user in the IAM console
# (Users > user > Security credentials > Enable console access, "require password reset").
source "$(dirname "$0")/common.sh"
GROUP="$PROJECT-team"
for u in "$@"; do
  if aws iam get-user --user-name "$u" >/dev/null 2>&1; then
    echo "user $u exists"
  else
    aws iam create-user --user-name "$u" --tags Key=Project,Value="$PROJECT" --query 'User.Arn' --output text
  fi
  aws iam add-user-to-group --group-name "$GROUP" --user-name "$u"
done
aws iam get-group --group-name "$GROUP" --query 'Users[].[UserName,CreateDate]' --output table
echo "Sign-in URL for the members: https://$(aws sts get-caller-identity --query Account --output text).signin.aws.amazon.com/console"
