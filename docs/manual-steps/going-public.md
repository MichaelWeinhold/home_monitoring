# Going public

**State.** The repository is public since 2026-12-29. It went public as itself, its history
kept and its private data removed forward, by the steps below in their order.
→ ADR 0045; #971.

Each box runs once. The scans print counts and locations, never a value. The flip is the
operator's act; an agent may run every other step. → ADR 0045, D8.

## Before the flip

- [ ] Every other follow-up of ADR 0045 is closed, and `main` carries their work:

      ```bash
      gh api 'repos/{owner}/{repo}/issues/971/sub_issues' \
        --jq '.[] | select(.state=="open") | "#\(.number) \(.title)"'
      gh repo view --json licenseInfo --jq '.licenseInfo.key'
      ```

      The first prints #978 alone, whose social preview needs a public repository. The
      second prints `mit`, which is true only once `interim` is on `main` (#958).
      ⚠️ The public sees the default branch; a flip before #958 shows the old README.

- [ ] Clone a fresh mirror, which carries every ref, `refs/pull/*` included, and run
      gitleaks over it:

      ```bash
      SCAN="$(mktemp -d)"
      git clone --mirror -q "$(gh repo view --json sshUrl --jq .sshUrl)" "$SCAN/repo.git"
      git -C "$SCAN/repo.git" rev-list --all --count
      gitleaks git "$SCAN/repo.git" --log-opts=--all --redact --no-banner
      ```

      gitleaks ends with `no leaks found`. Note the commit count for the check after the
      flip. ⚠️ `--redact` keeps a found secret off the terminal.

- [ ] Write the patterns of ADR 0045, D2 to `$SCAN/patterns.txt`, one extended regular
      expression per line, `.` escaped as `\.`:

      - `([0-9a-f]{2}[:-]){5}[0-9a-f]{2}`, any MAC address, which covers the router BSSID;
      - the home Wi-Fi network name;
      - the giveaway mailbox;
      - the two retired work addresses, the job address and the private address.

      ⚠️ The values are private: write them in `$SCAN` only, never in a file of this
      repository, an issue or a pull request.

- [ ] Scan the tree of `main`, the history of every ref, and every revision of the four
      bodies D2 edited:

      ```bash
      P="$SCAN/patterns.txt"; R="$SCAN/repo.git"
      for n in 545 137 674 832; do
        gh api graphql -F owner='{owner}' -F name='{repo}' -F n="$n" -f query='
          query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){
            issueOrPullRequest(number:$n){
              ... on Issue{userContentEdits(first:100){nodes{diff}}}
              ... on PullRequest{userContentEdits(first:100){nodes{diff}}}}}}' \
          --jq ".data.repository.issueOrPullRequest.userContentEdits.nodes[]
                | \"#$n\t\((.diff // \"\") | gsub(\"[\r\n\t]\"; \" \"))\""
      done > "$SCAN/revisions.tsv"
      i=0; while IFS= read -r p; do i=$((i+1))
        echo "pattern $i"
        echo "  tree:      $(git -C "$R" grep -l -i -E -e "$p" main -- | tr '\n' ' ')"
        echo "  history:   $(git -C "$R" log --all -i -G "$p" --format=%h | tr '\n' ' ')"
        echo "  revisions: $(grep -i -E -e "$p" "$SCAN/revisions.tsv" | cut -f1 | sort -u | tr '\n' ' ')"
      done < "$P"
      ```

      `tree` and `revisions` are empty for every pattern. `history` may list commits for
      the Wi-Fi name and the giveaway mailbox, and `b15ac9b`, `432c104`, `c955338` and
      `7e588c4` for the retired work address, which D2 keeps there. Any other location
      stops the flip and goes to the operator. ⚠️ `-G` reads an extended regular
      expression with or without `-E`.

- [ ] Scan the title, body and every comment and review of all issues and pull requests:

      ```bash
      gh issue list --state all --limit 5000 --json number,title,body,comments \
        --jq '.[] | "#\(.number)" as $n | ([.title, .body] + [.comments[].body])[]
              | gsub("[\r\n\t]"; " ") | "\($n)\t\(.)"' > "$SCAN/text.tsv"
      gh pr list --state all --limit 5000 --json number,title,body,comments,reviews \
        --jq '.[] | "PR \(.number)" as $n
              | ([.title, .body] + [.comments[].body] + [.reviews[].body])[]
              | gsub("[\r\n\t]"; " ") | "\($n)\t\(.)"' >> "$SCAN/text.tsv"
      gh api --paginate 'repos/{owner}/{repo}/pulls/comments?per_page=100' \
        --jq '.[] | "PR \(.pull_request_url | split("/") | last)\t\(.body | gsub("[\r\n\t]"; " "))"' \
        >> "$SCAN/text.tsv"
      i=0; while IFS= read -r p; do i=$((i+1))
        echo "pattern $i: $(grep -i -E -e "$p" "$SCAN/text.tsv" | cut -f1 | sort | uniq -c | tr '\n' ' ')"
      done < "$SCAN/patterns.txt"
      ```

      Every pattern prints nothing. A location is an edit by D2 still to make, with its
      old revisions deleted.

- [ ] Every commit since the noreply address took over carries it as author and
      committer:

      ```bash
      since="$(gh pr view 985 --json mergedAt --jq .mergedAt)"
      git -C "$SCAN/repo.git" log --all --since="$since" --format='%h %ae %ce' \
        | awk '$2 !~ /noreply/ || $3 !~ /noreply/ {print $1}'
      ```

      It prints nothing. ⚠️ A bare date in `--since` means that date at the current time
      of day, so it takes the merge's timestamp. → #975.

- [ ] Post the counts and locations from the four scans above as a comment on #971, with
      no value in it, then delete the scan folder: `rm -rf "$SCAN"`.

## The flip

- [ ] The operator, and only the operator, makes the repository public:

      ```bash
      gh repo edit --visibility public --accept-visibility-change-consequences
      ```

      ⚠️ It publishes every Actions log, erases stars and watchers, and disables push
      rulesets. The two rulesets here are branch rulesets and stay. → ADR 0045, *Context*.

## After the flip

- [ ] Turn on secret scanning, push protection, Dependabot alerts and private
      vulnerability reporting, which a private repository on this plan does not offer:

      ```bash
      gh api --method PATCH 'repos/{owner}/{repo}' \
        -f 'security_and_analysis[secret_scanning][status]=enabled' \
        -f 'security_and_analysis[secret_scanning_push_protection][status]=enabled'
      gh api --method PUT 'repos/{owner}/{repo}/vulnerability-alerts'
      gh api --method PUT 'repos/{owner}/{repo}/private-vulnerability-reporting'
      ```

      **Verify.**

      ```bash
      gh api 'repos/{owner}/{repo}' --jq '.visibility, .security_and_analysis'
      gh api 'repos/{owner}/{repo}/vulnerability-alerts' && echo alerts-on
      gh api 'repos/{owner}/{repo}/private-vulnerability-reporting' --jq .enabled
      ```

      `public`; `secret_scanning` and `secret_scanning_push_protection` `enabled`;
      `alerts-on`; `true`. Then replace the line in [github.md](github.md) that says
      secret scanning is not available with what is now true. → ADR 0045, D6 and D7.

- [ ] A fresh mirror counts no fewer commits than the count noted before the flip:
      `git clone --mirror` again and run `git rev-list --all --count`. → ADR 0045, D1.

- [ ] Upload the social preview and finish the front page by #978, which needed the
      repository public. → ADR 0045, D4.
